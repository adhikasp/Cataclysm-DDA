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
                          keeps away from where it was too strong, goes by night, rests and sleeps between
  forage [DX DY [HOURS]]  pick cattails, lotus, berries and what the underbrush hides, here or that many map tiles off
  hunt DX DY              draw what roams there, in steps from the store, to the doorway and fight it there
  post                    make this tile that doorway
  meet                    speak to the survivors in sight: invite, trade, help or keep away; `campaign` does it too
  campaign [HOURS]        all of it by itself for that long (24): sleep, heal, hunt what guards the good places,
                          and trips to those that are quiet; saves after each round.
                          What is safe or wise (where to go, whether to turn back, what to do with the day) the decision
                          model chooses from the facts; what it is unsure of it hands back, and waits: see `cdda-agent watch`.
                          With `campaign HOURS alone` it asks nobody
  places                  how it ranks what is on the map
  judge DX DY avoid|risky|fine [WHY]   what the watcher thinks of that map tile, counted from home: `avoid` is never
                          offered again, the others are told to the model with the facts
  build @X,Y NAME         build something on that tile, taking it up again after each fight
  make [N] NAME           the same for crafting, or go on with one lying half done
  haul @X,Y @X,Y NAMES    drag what fits no bag from one tile to another
  sleep                   until rested, in the den, getting up for whatever attacks
  secure                  shut the doors around
  push @X,Y @X,Y          drag furniture from one tile to another, for example into a gap in the wall
  read NAME               read a book as long as there is something to learn
  wait [MINUTES]          let time pass, getting up for whatever attacks
  car @X,Y                look over the vehicle there: does it run, and what is missing
  smash @X,Y              break furniture for planks and nails
  board [RADIUS]          nail planks over the windows around (10)
  outfit                  make what a bare house still gives: a sharp stone, bandages and a bag from a flag, a stake
  recover NAME            fetch a weapon lying around and take it in hand
  den                     make this tile the place to rest and sleep, best a room without windows
"""
import functools
import heapq
import itertools
import json
import re
import shutil
import sys
import time
import traceback
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

# How dangerous one of them is, a plain zombie being 1. First match counts.
DANGER = [("amalgamation", 8), ("hulk", 30), ("brute", 9), ("turret", 40), ("soldier", 4), ("shocker", 5), ("tough", 1.8),
          ("spitter", 2.5), ("boomer", 1.5), ("skeleton", 2), ("grabber", 2.5), ("bear", 8),
          ("moose", 6), ("cougar", 5), ("wolf", 3), ("mi-go", 20), ("child", .5), ("brainless", .7),
          ("swimmer", 1.5), ("hunter", 4), ("predator", 7), ("necro", 5), ("zombie", 1),
          ("wasp", 8), ("spider", 5), ("dog", 1.5), ("fungal", 4)]

# The same for every monster by its full name, worked out of the game's data by danger.py.
try:
    RATED = json.loads((Path(__file__).resolve().parent / "danger.json").read_text())
except (OSError, ValueError):
    RATED = {}

# What a player knows about them, for the decider.
HABITS = [("pupating", "armoured and its flesh closes faster than a light weapon cuts it: no fight to win, but it crawls "
           "slower than a healthy walker: walk away early or put a door between you, never let it get a hold"),
          ("feral", "throws stones from afar, so distance does not help, close in or get out of its sight"),
          ("thorny", "slow on its feet, but shoots a dart at whoever it sees from up to some ten metres: the poison halves the "
           "speed, and then everything catches up: get out of its sight, or at it while nothing else is near"),
          ("nomex|firefighter", "its coat takes most of every blow: a long fight, and it is as fast as a walker"),
          ("hunter", "fast, cannot be outrun, leaps from afar"),
          ("spitter", "spits acid from afar"), ("boomer", "bursts into bile when killed next to you"),
          ("shocker", "shoots lightning"), ("runner", "fast, cannot be outrun"),
          ("dog", "fast, cannot be outrun"), ("grabber", "grabs and holds"),
          ("wasp", "flies much faster than anyone runs and its sting takes the breath, get behind a door"),
          ("amalgamation", "much faster than anyone runs, bites and jumps back, again and again; running only "
           "costs breath, and six of ten blows do not even scratch it: keep out of its sight, behind a shut door, where "
           "it lurks for a long time; once it has found you, stand in a doorway and strike whenever it is next to you, rest "
           "when it jumps back: one was beaten so at 1.8 times our strength, for a few small bites; in the open it killed us"),
          ("biter", "bites through armour and shrugs off blunt blows, a door between you is the only good answer"),
          ("^person$", "no human but a thing of the portal storm: it cannot be killed and sees through walls, but walks at a quarter of "
           "a healthy walker's speed and is gone after some fifteen minutes; its touch brings nightmares for ten days. Keep six steps away "
           "in a room with two ways out, and walk around it"),
          ("flatlander|impossible shape", "a thing of the portal storm, gone in three minutes at most; it dazes but hardly hurts: not worth a fight"),
          ("giant appendage", "a thing of the portal storm, gone in less than a minute; cannot be killed and hits very hard: step out of its reach"),
          ("crawling", "slow"), ("tough", "hits hard, takes many blows")]

# What is worth carrying home, and how much. First match counts; 0 means leave it.
GUN = (r"\bglock|holster|pistol|rifle|shotgun|revolver|carbine|\bsmg\b|submachine|\d rounds\]|\bacp\b|\d ?mm\b.*(jhp|fmj)|"
       r"\.(22|223|308|357|38|40|44|45|50)\b|crossbow|grenade")
# What is never walked past: it goes first in a search, is named aloud when it has to stay, and is come back for.
PRECIOUS = re.compile(
    r"\bglock|desert eagle|\bm4\b|\bm16|\bar-?15|\bak-?\d|remington|mossberg|\b(pistol|rifle|shotgun|revolver|carbine|crossbow|smg)\b"
    r"(?! (case|magazine pouch|bolts?\b.*broken))|submachine|\bgrenade|\bacp\b|\d ?mm\b|\d x ?\d+mm|\b(00|bird|buck) ?shot|shotgun shell|"
    r"\.(22|223|30-06|308|357|38|40|44|45|50|300)\b|ballistic vest|ballistic plate|kevlar vest|plate carrier|body armou?r|army helmet|"
    r"(tactical|ballistic|riot) helmet|night vision|gas mask|load bearing vest|assault pack|military rucksack|"
    r"\b(katana|machete|combat knife|longsword|broadsword|battle ?axe|nodachi)\b|welder|bionic|\bCBM\b|"
    r"integrated toolset|suppressor|silencer|\b(red dot|holographic|telescopic) sight|rifle scope", re.I)
CHEAP = re.compile(r"casing|replica|\btoy\b|\bbb\b|broken|airsoft|magazine pouch|nail gun|paintball|spill|book|\bmap\b|wrench|socket", re.I)
RUBBISH = r"corpse|rotten|dirty|filthy|broken|used |empty|flyer|newspaper|wrapper|pamphlet"
# what the next levels of a skill are good for, told to the model that picks the exercise
UNLOCKS = [
    ("food handling", "at 3, with survival 2, acorns become food, and they lie about in heaps; better meals lift the mood"),
    ("fabrication", "at 2 doors and walls can be built, at 3 better tools and armor"),
    ("survival", "more is found when foraging, and at 2 or 3 more can be made from it"),
    ("dodg", "fewer blows land: what the survivor dies of is fights"),
    ("melee|bashing", "blows land more often and harder with the weapon in hand"),
    ("health care", "wounds heal faster and bandages do more"),
    ("athletics", "less breath lost in running away"),
    ("throwing", "birds can be hit for meat"),
    ("pistol|rifle|shotgun|submachine|marksman", "the strong dead and the gangs fall before they reach him"),
    ("mechanics", "cars can be repaired and plated"),
    ("electronics", "lamps, radios and batteries can be built"),
    ("tailoring", "clothes are mended and fitted"),
]

WORTH = [(GUN, 9),
         (r"ballistic|kevlar|stun gun|taser|tear gas|pepper spray|gas mask|body armou?r|night vision", 9),
         (RUBBISH, 0),
         (r"seasoning|cinnamon|pepper\b|\bsalt\b|curry|mustard|mayonnaise|ketchup|tea leaves|tea bag|sunscreen|antacid|"
          r"heartburn|birth control|faucet|cough syrup", 0),
         (r"backpack|duffel|rucksack|hiking pack|gym bag|messenger bag", 9),
         (r"cotton sheet|alcohol wipe|saline|cotton ball", 7),
         (r"introduction|textbook|handbook|manual|how to|\bguide to|for beginners|for dummies|advanced |principles|"
          r"fundamentals|engineering|mechanic|carpent|\bcook|recipe|tailor|first aid|marksman|self.defense|martial|"
          r"survival|under the hood|do.it.yourself|diy", 7),
         (r"first aid|bandage|antiseptic|disinfect|antibiotic|aspirin|ibuprofen|painkill|codeine|"
          r"tramadol|oxycodone|vitamin|tourniquet|suture", 8),
         (r"hammer|\bsaw\b|hacksaw|screwdriver|wrench|crowbar|pliers|\baxe\b|hatchet|shovel|drill|"
          r"multitool|swiss|toolbox|tool set|solder|welder|torch|bolt cutter|sewing|tailor|scissors", 8),
         (r"pistol|rifle|shotgun|revolver|\bbow\b|crossbow|ammo|\brounds?\b(?! eye)|cartridge|magazine \(|\bshell|"
          r"machete|katana|sword|combat knife|butcher knife|hunting knife|spear|\bbat\b", 8),
         (r"\d+ food\b|\begg\b|\beggs\b|cheese|\bmeal\b|potato|carrot|apple|orange|banana|bread|sausage|bacon|"
          r"dehydrated|powdered|lentil|pemmican|energy|(?<!soap )\bbar\b", 6),
         (r"\bcan\b|canned|\bjar\b|\bmre\b|\brice|flour|pasta|spaghetti|macaroni|\boat|cereal|jerky|nuts|"
          r"peanut|granola|protein|chocolate|candy|cracker|chips|sugar|\bsalt\b|honey|soup|beans|tuna|"
          r"sardine|spam|soda|juice|water|milk|cola|coffee|\btea\b|raisin|dried|pickle", 6),
         (r"\bpot\b|frying pan|\bpan\b|canteen|gallon jug|water purif|lighter|matches|knife|battery|"
          r"flashlight|lantern|thread|needle|\brope\b|duct tape|glue|nail|charcoal|sleeping bag|blanket|"
          r"radio|bottle|manual|handbook|cookbook|guide|\bplank\b|bleach|candle|cleaver|long string|copper pot", 5)]

# The dead who carried more than their clothes.
BEARER = re.compile(r"corpse of .*(cop\b|soldier|swat|guard|survivor|hunter|scientist|technician|bio-op|feral|necro)", re.I)

# Worn as soon as it is found, for the room in it.
BAG = re.compile(r"assault pack|backpack|duffel|rucksack|hiking pack|gym bag|messenger bag|makeshift sling", re.I)


# What is put on as soon as it is found when nothing covers that part yet: what is good, and what counts as cover.
CLOTHES = {"feet": (r"\b(boots|sneakers|(running|leather|hiking|dress) shoes)\b", r"boots|shoes|sneakers|sandals"),
           "hands": (r"\b(leather|work|tactical|light|driving|fingerless) gloves\b", r"gloves|mittens|gauntlets"),
           "head": (r"helmet|hard hat", r"helmet|\bhat\b|\bcap\b|hood"),
           "legs": (r"\b(jeans|(cargo|leather|army|work) pants)\b", r"jeans|pants|trousers|jumpsuit|coveralls"),
           "body": (r"(leather|jean|army|motorcycle) jacket|leather vest|trenchcoat|duster|hoodie", r"jacket|coat|vest|duster|hoodie")}


def first_match(table, name, other):
    name = name.lower()
    return next((v for k, v in table if re.search(k, name)), other)


@functools.cache
def foods():
    """Every food of the game as (names, its entry, what looks a key up there or in what it is copied from), out of the game's own data."""
    raw = {}
    for file in (Path(__file__).parents[2] / "data/json/items").rglob("*.json"):
        for i in json.loads(file.read_text()):
            if key := i.get("id", i.get("abstract")):
                raw.setdefault(key if isinstance(key, str) else key[0], i)

    def get(i, key, other):
        for _ in range(9):
            if i is None or key in i:
                break
            i = raw.get(i.get("copy-from"))
        return other if i is None else i.get(key, other)
    found = []
    for i in raw.values():
        if "id" in i and get(i, "comestible_type", "") == "FOOD":
            name = get(i, "name", "")
            name = name if isinstance(name, dict) else {"str": name}
            found.append(({name[k].lower() for k in ("str", "str_sp", "str_pl") if name.get(k)} | {name.get("str", "").lower() + "s"}, i, get))
    return found


@functools.cache
def edible_names():
    """Every food that feeds and is not foul, by its names."""
    names = set()
    for called, i, get in foods():
        if get(i, "calories", 0) >= 30 and get(i, "fun", 0) > -10:
            names |= called
    return {n for n in names if not re.search(r"tainted|human|mutant|acorn|\bnuts?\b|in shell|seed|\bdough|batter", n)} - {"s", ""}


DAILY = {"vitC": ("vitamin c", 90e3), "iron": ("iron", 18e3), "calcium": ("calcium", 1e6)}  # the game's id, its eating menu's word, a day's need in μg


@functools.cache
def vitamin_table():
    """What part of a day's need one portion holds, by name."""
    table = {}
    for called, i, get in foods():
        holds = {}
        for entry in get(i, "vitamins", None) or []:
            m = re.match(r"([\d.]+) ?(mg|g)?", str(entry[1]))
            if entry[0] in DAILY and m:
                word, need = DAILY[entry[0]]
                holds[word] = float(m[1]) / 96 if isinstance(entry[1], int) else float(m[1]) * {"mg": 1e3, "g": 1e6}.get(m[2], 1) / need
        for name in called:
            table.setdefault(name, holds)
    return table


def plain_name(name):
    """The name of what a line of a list holds, without number, pack and state."""
    name = re.sub(r"^\W*(\d+ x |[\d.]+ ?(lbs?|mL|L|kg|g) (of )?|\d+ )?", "", name.split(" > ")[-1])
    return re.sub(r" ?[(\[⁺].*", "", name).strip().lower()


def edible(name):
    """Whether that line of a list names food, in whatever it is packed."""
    return plain_name(name) in edible_names()


def danger_of(name):
    """By its full name, or by what the name says where that is worse or all there is."""
    rated, said = RATED.get(name.lower()), first_match(DANGER, name, None)
    if rated is None:
        return 2 if said is None else said
    return rated if said is None or said == 1 else max(rated, said)


# What stays in the pockets when the loot is dropped at home.
KIT = ["holster", "1 hammer", "Halligan", "bread knife", "screwdriver set", "pipe mace", "4 plastic bottle > 500mL", "bandage", "gauze", "first aid", "naproxen", "ibuprofen", "aspirin", "antiseptic", "20 alcohol wipe", "1 lighter", "matches", "1 flashlight", "night vision", "6 light battery",
       "stun gun", "4 tramadol", "4 acetaminophen", "4 codeine", "tear gas", "2 ESAPI ballistic plate", "2 side plate", "smartphone (UPS)", "protein ration", "pocket watch", "whistle", "ear plugs", "inhaler", "4 soap bar"]
# In the order to try; the plain and the perishable first.
FOOD = ["soup", "canned", "cheese spread", "protein ration", "jerky", "oatmeal", "fruit", "jam", "cereal", "cracker",
        "chips", "granola", "nuts", "peanut butter", "pastries", "bread", "bacon", "sausage", "cheese", "pickles", "beans",
        "fast noodles", "chocolate", "candy", "honey", "tomato sauce", "pesto", "cattail stalk", "lotus", "berries", "boiled noodles", "cooked ",
        "potato", "tortilla", "flatbread",
        "dog food", "cat food"]  # not nice, but a day's food each
DRINK = ["clean water", "apple cider", "juice", "soda", "cola", "milk", "tea", "broth", "soup", "canned fruit",
         "water"]  # from a tap or a tank: seldom bad, thirst is worse

# What a place promises, by its name on the map; 0 is not worth the walk.
PLACES = [(r"lab|microlab|military|bunker|nest|hive|crater|triffid|anthill|mine|sewer|subway|prison", 0),
          (r"hardware|home improvement|outdoors|\bgun\b|hunting|sporting|surplus", 12),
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


class Halt(BaseException):
    """Whoever was asked wants it all to end here: no skill may take it for one of its own troubles and go on."""


class Autopilot:
    def __init__(self, ask, decider, state_dir):
        self.tally_file = state_dir / "tally.json"
        try:
            self.tally = json.loads(self.tally_file.read_text())
        except (OSError, ValueError):
            self.tally = {"looks": 0, "acts": 0}

        def counted(line):  # how much the code does on its own, beside decisions.jsonl and breaker.jsonl
            self.tally["looks" if re.match("state|look|inv|gear|route|overmap|recipes|find|screen|shot", line) else "acts"] += 1
            return ask(line)
        self.ask, self.decider = counted, decider
        self.log_lines = []
        self.refused = ""  # why the last walk was not possible
        self.seen_file = state_dir / "seen.json"
        try:
            self.seen = json.loads(self.seen_file.read_text())
        except (OSError, ValueError):
            self.seen = {}
        self.messages = []
        self.noticed = {}
        self.last = None  # the latest look around
        self.turns_fought = 0
        self.dropped = {}
        self.frisked = set()  # weapon: where it was let go for a better one
        self.lost = None  # the weapon last reported as knocked away
        self.against = None  # whether the weapon in hand was chosen for armour
        self.changed = -99  # when it was last changed for another
        self.useless = 0  # blows in a row that did no harm
        self.heavy = False  # whether a blow with the weapon in hand costs much breath
        self.soapless = -99  # the hour when soap could last not be made
        self.sheltered = -99  # the hour when he last went indoors from a fight
        self.torch = None  # not known yet: it may have been left on
        self.killed = 0
        self.told = 0
        self.lacking = set()  # needs already reported as unmet
        self.in_need = False  # the last long activity stopped for food, drink or sleep
        self.retries = {}
        self.treating = False
        self.enemies = set()  # kinds that were hostile; one that bites and backs off is "neutral" meanwhile
        self.base_file = state_dir / "base.json"
        self.den_file = state_dir / "den.json"
        self.post_file = state_dir / "post.json"
        self.dose_file = state_dir / "last_dose"
        self.state_dir = state_dir
        self.trips_file = state_dir / "trips.json"
        self.live_file = state_dir / "live.log"
        self.again, self.pick_orders = 1, None
        self.breaker = False  # whether someone is there to be asked, see handback()
        self.dousing, self.fire_asked = False, -99
        self.question_file, self.answer_file = state_dir / "breaker.json", state_dir / "breaker-answer.json"
        try:
            self.trips = json.loads(self.trips_file.read_text())
        except (OSError, ValueError):
            self.trips = {"visited": {}, "hazards": []}
        self.no_lamp = self.trips.get("no_lamp", False)
        self.tipsy = self.trips.get("tipsy", -99)
        self.shrugged = self.trips.setdefault("shrugged", {})  # name: how often the usual weapon did it no harm
        self.built = []  # map tiles with a building on them, from the last look at the overmap

    # --- talking to the game

    def do(self, line):
        r = self.ask(line)
        if "only works on the main map" in r.get("error", "") and r.get("category") in ("POPUP_WAIT", "UILIST"):
            self.dismiss()  # a notice that the command before left open would swallow all that follow
            r = self.ask(line)
        for _ in range(12):  # a companion in a doorway stops every walk
            if not line.startswith(("goto", "travel")) or "NPC in the way" not in str(r.get("messages")) or not self.swap_places():
                break
            r = self.ask(line)
        self.messages += [m for m in r.get("messages", []) if "safe mode" not in m]
        for n in r.get("noticed", []):  # food and ripe plants passed on a walk
            self.noticed[n["x"], n["y"], n["z"]] = n["name"]
        if re.fullmatch(r"look \d+", line) and not self.dousing:
            self.fire_watch(r)
        if r.get("category") == "POPUP_WAIT":  # only news, such as an achievement
            r = {"stopped": "a popup came up", **self.dismiss()}
        for _ in range(5):  # an enemy came in sight meanwhile, and maybe one more
            if r.get("category") == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
                r = {"stopped": "interrupted", **self.ask("act YES")}
        for _ in range(4):  # out of breath, and with a heavy load again a little further on
            if r.get("category") == "UILIST" and not r.get("menu"):  # the answer came before the menu was up
                r = {**r, **self.ask("state")}
            if "struggle to continue" not in str((r.get("menu") or {}).get("title", "")):
                break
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
        if r.get("category") == "CANCEL_ACTIVITY_OR_IGNORE_QUERY" and re.search(r"(spotted|heard|hear|see|close|attack\w*|hurt|hit|pain)\b.*Stop ", str(r.get("menu", "")) + self.question(r)):
            self.ask("act YES")  # somebody came into view while catching breath: stop and look
            r = {**self.ask("state"), "stopped": "something came into view"}
        r = self.theirs(r)
        if self.talking:  # converse() answers what comes up
            return r
        if r.get("category") == "DIALOGUE":  # strangers walk up and begin to talk on their own
            self.converse()
            r = {**self.ask("state"), "stopped": "somebody came to talk"}
        # a question or a window in the way is for the caller to answer
        if r.get("category", "DEFAULTMODE") != "DEFAULTMODE":
            self.check_alive()
            if self.breaker:
                self.handback("question", f"the game asks something after `{line}`: {self.question(r) or r['category']}",
                              {"go": "it is answered by hand, carry on"})
                return {**self.ask("state"), "stopped": "sorted out by hand"}
            raise Stop("the game asks something, see `state`")
        return r

    def theirs(self, r):
        """Others live here and mind: leave what is theirs alone, now and later."""
        asked = " ".join(re.findall(r"\w+", self.question(r)))  # the lines are broken anywhere
        taken = re.search("considered stealing from (.+?) continue", asked)
        owner = taken or re.search("in the territory of (.+?) they probably won t appreciate", asked)
        if r.get("category") != "YESNO" and not taken or not owner:
            return r
        pos = self.ask("state")["pos"]
        self.trips.setdefault("owned", {})[f"{pos[0] // 24},{pos[1] // 24}"] = owner[1]
        self.say(f"what is here belongs to {owner[1]}: leaving it alone")
        return {**self.ask("act NEVER" if taken else "act NO"), "stopped": f"it belongs to {owner[1]}"}

    def owned(self, x, y):
        return f"{x // 24},{y // 24}" in self.trips.get("owned", {})

    def step_into(self, r):
        """Slime only slows, so walk on; out of anything else."""
        why = re.search(r"Really step into ([^?]*)", self.question(r))[1].strip()
        if re.fullmatch(r"(thin |thick )?sludge trail", why):
            return {**self.ask("act YES"), "stopped": f"{why} in the way"}
        self.ask("act NO")
        return {**self.ask("state"), "stopped": f"{why} in the way"}

    def handback(self, kind, why, options, text="", rule=None):
        """The circuit breaker: what is too unclear for a rule goes to whoever watches (`cdda-agent watch`), who may
        also play on by hand before the answer. The game is turn-based, so waiting costs nothing.
        Gives back [choice, how often]; with nobody there it is the rule's."""
        if not self.breaker:
            return [rule, 1]
        self.keep_notes()
        self.answer_file.unlink(missing_ok=True)
        question = {"kind": kind, "why": why, "text": text, "rule": rule,
                    "options": {**options, "stop": "end the autopilot here"}}
        self.say(f"BREAKER ({kind}): {why}")
        self.question_file.write_text(json.dumps(question, ensure_ascii=False))
        while not self.answer_file.exists():
            time.sleep(.3)
        choice, times, note = json.loads(self.answer_file.read_text())
        self.answer_file.unlink()
        self.question_file.unlink()
        with (self.state_dir / "breaker.jsonl").open("a") as f:  # what better rules could be made from
            f.write(json.dumps({**question, "answer": choice, "times": times, "note": note}, ensure_ascii=False) + "\n")
        self.say(f"ANSWER: {choice}" + (f" x{times}" if times > 1 else "") + (f", {note}" if note else ""))
        if choice == "stop":
            raise Halt("told to stop: " + why)
        self.load_notes()  # other skills may have run meanwhile
        self.last = None
        return [choice, times]

    def judge(self, kind, text, ask, options, rule, up=False, grave=False):
        """What is safe or wise is no matter for a fixed rule: the model chooses from the facts, and when it is unsure
        whoever watches does. Only with neither of them there it is @p rule, which should be the careful one. With @p up it is always the
        watcher's: to leave the house is what the survivor dies of, and it comes up a few times a day at most. With @p grave it is when
        the model would be bolder than the careful rule: it walked around a gang of twenty that had seen it, and died."""
        if len(options) < 2:
            return next(iter(options), rule)
        choice, d = self.decider.pick(kind, text, ask, options, rule), self.decider
        if not self.breaker or d.said and d.sure >= d.UNSURE and not (up and choice not in ("wait", "stay")) and \
                not (grave and choice != rule):
            return choice
        said = f"the model leans to {d.said}, {d.sure:.0%} sure" if d.said else "the model gave no answer"
        picked, self.again = self.handback(kind, f"{ask} ({said})", options, text, rule)
        return picked

    def keep_notes(self):
        self.seen_file.write_text(json.dumps(self.seen, ensure_ascii=False))
        self.trips_file.write_text(json.dumps(self.trips))
        self.tally_file.write_text(json.dumps(self.tally))

    def load_notes(self):
        self.seen = json.loads(self.seen_file.read_text())
        self.trips = json.loads(self.trips_file.read_text())
        self.shrugged = self.trips.setdefault("shrugged", {})
        self.torch = None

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
        with self.live_file.open("a") as f:  # to follow a long skill while it runs
            f.write(text + "\n")

    def state(self):
        s = self.do("state")
        if s.get("safe_mode_stopped"):
            # the skills watch the enemies themselves
            self.do("act ignore_enemy")
        if self.last and self.plain(s["wielding"]) != self.plain(self.last["wielding"]):
            self.say(f"in hand now: {s['wielding']}, before: {self.last['wielding']}")
        if self.bars(s["hp"].get("torso", "")):
            self.last = s
        self.enemies |= {c["name"] for c in s.get("creatures", []) if c["attitude"] == "hostile"}
        for c in s.get("creatures", []):
            if re.search(r"^(chicken|domestic (duck|goose|turkey))$", c["name"]) and not c.get("dz"):
                self.trips.setdefault("hens", {})[f"{(s['pos'][0] + c['dx']) // 24},{(s['pos'][1] + c['dy']) // 24}"] = self.hours(s)
        self.far_off(s)
        known = self.trips.setdefault("people", {})
        for c in s.get("creatures", []):
            if c.get("person"):
                x, y, z = s["pos"]
                known.setdefault(c["name"], {"follower": False, "stands": ""}).update(
                    at=[x + c["dx"], y + c["dy"], z + c.get("dz", 0)], seen=round(self.hours(s), 2))
        return s

    def far_off(self, s):
        """What was only seen from afar is no encounter, but the next trip should know of it."""
        home, now = self.base_tile() or s["pos"], round(self.hours(s), 2)
        for c in self.hostiles(s):
            at = [(s["pos"][0] + c["dx"]) // 24, (s["pos"][1] + c["dy"]) // 24]
            if c["dist"] <= 30 or danger_of(c["name"]) < 1.5 or max(abs(at[i] - home[i] // 24) for i in (0, 1)) < 2 or \
                    any(h[4] == c["name"] and abs(now - h[3]) < 24 and max(abs(h[0] - at[0]), abs(h[1] - at[1])) < 2 for h in self.trips["hazards"]):
                continue
            self.trips["hazards"].append([*at, round(danger_of(c["name"]) * self.bars(c["health"]) / 5, 1), now, c["name"]])
            self.say(f"seen from afar, kept in mind: {c['name']} at map tile {at[0] - home[0] // 24:+d},{at[1] - home[1] // 24:+d}")

    def hostiles(self, s, within=60):
        return [c for c in s.get("creatures", []) if c["dist"] <= within and not c.get("dz") and
                (c["attitude"] == "hostile" or c["attitude"] == "neutral" and not c.get("person") and
                 # one that stands right here in between bites blocks the way just the same
                 (c["name"] in self.enemies or c["dist"] <= 2 and first_match(DANGER, c["name"], None) is not None))]

    @staticmethod
    def bars(text):
        return sum({"|": 1, "\\": .5}.get(ch, 0) for ch in text)

    def worst_hp(self, s):
        return min(self.bars(s["hp"][k]) for k in ("torso", "head") if k in s["hp"])

    def danger(self, creatures):
        """Those near count fully, those far hardly."""
        return sum(danger_of(c["name"]) * self.bars(c["health"]) / 5 *
                   min(1, 12 / max(c["dist"], 1)) for c in creatures)

    def describe(self, s, foes):
        return (f"Health (5 bars is full): head {self.bars(s['hp'].get('head', ''))}, torso "
                f"{self.bars(s['hp']['torso'])}. Stamina {self.bars(s['stamina'])} of 5. "
                f"{s['pain'] or 'No pain'}. Weapon: {s['wielding']}.{self.weakness(s)}\nEnemies: " +
                ("; ".join(f"{c['name']}{' (a human with ' + (c['wields'] or 'empty hands') + ')' if c.get('person') else ''} "
                           f"{c['dist']} m away, health {self.bars(c['health'])} of 5"
                           for c in sorted(foes, key=lambda c: c["dist"])[:8]) or "none") +
                (f"; and {len(foes) - 8} more behind them" if len(foes) > 8 else "") + "." +
                "".join(f" A {c['name']}: {habit}." for name, c in {c["name"]: c for c in foes}.items()
                        if (habit := first_match(HABITS, name, ""))))

    # --- people

    def strangers(self, s, within=24):
        """People on this floor who neither attack nor follow."""
        return [c for c in s.get("creatures", []) if c.get("person") and not c["follows"] and c["attitude"] != "hostile" and
                c["dist"] <= within and not c.get("dz")]

    def about_us(self, s):
        """What a stranger and a companion would mean now."""
        food, with_us = self.food_left(), sum(p["follower"] for p in self.trips["people"].values())
        return (f"{self.describe(s, self.hostiles(s))} Food at home: {food} portions, {food / 3.5:.0f} days for one, {food / 3.5 / (with_us + 2):.0f} "
                f"with one companion more{f'; water {self.stock:.0f} L' if self.stock else ''}. Companions now: {with_us or 'none, the survivor is lonely'}.")

    def meet(self, s):
        """Somebody who is no enemy is in sight: whether to speak to them. @return whether there was a talk."""
        now = self.hours(s)
        self.welcome(s)
        for c in self.strangers(s):
            known = self.trips["people"][c["name"]]
            if now - known.get("met", -99) < 6 or self.hostiles(s, 12):  # they think it over for six hours themselves
                continue
            known["met"] = now
            if "flee" in c["mood"].lower():  # no word gets through for a day
                known["stands"] = "Was afraid of the survivor and ran."
                self.say(f"{c['name']} is afraid and will not talk today")
                continue
            # to lay the weapon down first would not help: they made up their mind when they came into this world
            options = {"talk": "speak to them from here", "leave": "say nothing and carry on with what the survivor was doing"}
            if not self.away(s) or s["pos"][2] == 0:
                options["retreat"] = "keep away from them: go home, or stay behind the locked door there"
            choice = self.judge("meet", f"{self.about_us(s)}\n{c['name']}, a stranger, {c['dist']} m away, holds {c['wields'] or 'nothing'}, "
                                f"{c['attitude']}, {c['mood']}, health {self.bars(c['health'])} of 5. {known['stands']}".strip(),
                                "Another survivor is in sight. They may become a companion, who helps to fight, carry and work and eats as much "
                                "as the survivor does; they may trade, ask for help, or rob and kill. What to do?", options, "leave")
            self.say(f"met {c['name']}, who holds {c['wields'] or 'nothing'}: {choice}")
            if choice == "retreat":
                if self.away(s):
                    raise Stop(f"keeping away from {c['name']}")
                continue
            if choice == "leave":
                continue
            self.speak_to(c["name"])
            return True
        return False

    def speak_to(self, name):
        r = self.ask("act chat")
        for _ in range(2):  # straight to them if nobody else is near, or "Talk to NAME", or "Talk to" and then a list of names
            if not r.get("menu") or r.get("category") == "DIALOGUE":
                break
            entries = r["menu"]["entries"]
            n = next((i for i, e in enumerate(entries) if name in e), next((i for i, e in enumerate(entries) if "Talk to" in e), None))
            if n is None:
                break
            r = self.ask(f"pick {n}")
        if r.get("category") == "DIALOGUE":
            self.converse(name)
            return
        for _ in range(3):
            if self.ask("state").get("category", "DEFAULTMODE") == "DEFAULTMODE":
                break
            self.ask("act QUIT")
        why = " ".join(m for m in r.get("messages", []) if name.split()[0] in m)
        self.trips["people"][name]["stands"] = f"Would not talk last time: {why or 'no answer'}"
        self.say(f"{name} does not talk: {why or 'no answer'}")

    talking = False

    def converse(self, name=None):
        """The talk that is open, to its end; every answer is the model's choice."""
        self.talking = True
        try:
            talks = self.answers(name)
        finally:
            self.talking = False
        s = self.state()
        for name, so_far in talks.items():
            if name != "a voice":
                self.after_talk(s, name, so_far)
        self.welcome(s)

    def welcome(self, s):
        """Take note of those who follow since the last look, whoever did the talking."""
        for c in s.get("creatures", []):
            if not c.get("person"):
                continue
            known = self.trips["people"].setdefault(c["name"], {"follower": False, "stands": "", "at": s["pos"]})
            known["seen"] = self.hours(s)
            if c.get("follows") and not known["follower"]:
                known["follower"] = True
                self.say(f"{c['name']} comes along from now on")
                self.joined(c["name"])
            elif known["follower"] and not c.get("follows"):
                known["follower"] = False
                self.say(f"{c['name']} does not follow any more")

    def after_talk(self, s, name, so_far):
        known = self.trips["people"].setdefault(name, {"follower": False, "stands": "", "at": s["pos"]})
        known.update(met=self.hours(s), stands=f"Spoken to before, the end of it: {' / '.join(so_far[-4:])}")

    def answers(self, name):
        """@return what was said, by name: when one is done the next may step up at once."""
        talks, so_far, self.again, refused = {}, [], 1, set()
        for _ in range(30):
            r = self.ask("state")
            self.messages += r.get("messages", [])
            where = r.get("category", "DEFAULTMODE")
            if where == "DEFAULTMODE":
                break
            if where == "YESNO":
                asked = re.sub(r"\s+", " ", " ".join(re.findall(r"[\w',.!?-]+", self.question(r))))
                asked = re.sub(r"^.*'lines' | ?Case Sensitive.*$", "", asked)
                sure = self.judge("talk", f"{self.about_us(r)}\nSo far: {' / '.join(so_far[-8:])}", f"The game asks about the answer just given: {asked}",
                                  {"yes": "go through with it", "no": "rather not"}, "no")
                self.ask("act YES" if sure == "yes" else "act NO")
                if sure == "no" and so_far:
                    refused.add(so_far[-1].removeprefix("survivor: "))
                    so_far[-1] += " (thought better of it, not said)"
                continue
            if "talk" not in r:  # a trade, or a list to choose from
                picked, _n = self.handback("talk", f"a window opened while talking to {name}. Read it with `screen`. In a trade `key LETTER RIGHT` marks "
                                           "an item, `key TAB` changes sides, `act CONFIRM` and `act YES` close the deal", {"go": "it is done by hand, carry on"}, rule="close")
                if picked == "close":
                    self.ask("act QUIT")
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
            choice = self.judge("talk", text, "What should the survivor answer? A percentage is the chance that it works. A failed threat or lie "
                                "can turn them into an enemy. Who demands weapons and raised hands is a robber, and attacks if the talk ends "
                                "without that. A companion who agrees comes along, helps and eats.", answers, list(answers)[-1])
            if self.ask("state").get("talk") != t:  # played on by hand meanwhile
                continue
            so_far.append(f"survivor: {answers[choice]}")
            self.say("  " + " -> ".join(so_far[-2:]))
            self.ask(f"pick {choice.split('_')[1]}")
        else:
            self.handback("talk", f"the talk with {name} does not end", {"go": "it is ended by hand, carry on"})
        return talks

    def joined(self, name):
        """Somebody new follows the survivor: nothing is ordered yet, they come along until the next trip is planned."""

    def mates(self, s, within=24):
        """Companions on this floor."""
        return [c for c in s.get("creatures", []) if c.get("person") and c["follows"] and c["dist"] <= within and not c.get("dz")]

    def along(self, s):
        """The companions who come along, by name; one on guard stays where they are."""
        return [c["name"] for c in self.mates(s, 60) if c.get("mood") == "Following"]

    def regroup(self, names):
        """A companion who comes along falls behind on a long walk: let them catch up, for two minutes at most."""
        for _ in range(12 if names else 0):
            s = self.state()
            near = {c["name"]: c["dist"] for c in self.mates(s, 60)}
            late = [n for n in names if near.get(n, 99) > 4]
            if not late or self.hostiles(s, 30):
                return
            self.do("act pause 10")
        if names:
            self.say(f"{' and '.join(late)} fell behind and did not catch up")

    def mouths(self):
        """How many live on the stores: the survivor, and every companion seen in the last three days."""
        now = self.hours(self.last) if self.last.get("date") else 0
        return 1 + sum(p["follower"] and now - p.get("seen", now) < 72 for p in self.trips.get("people", {}).values())

    def eaten(self):
        """Portions a day, in words."""
        n = self.mouths()
        return "three to four" if n == 1 else f"{3 * n} to {4 * n} (by {n} people)"

    def order(self, text, name):
        """Call an order to a companion within hearing: "Tell NAME to guard" with one, or a list of names with several."""
        r = self.ask("act chat")
        for want in (text, re.escape(name)):
            if r.get("category") != "UILIST":
                break
            n = next((i for i, e in enumerate(r["menu"]["entries"]) if re.search(want, e) and "(disabled)" not in e), None)
            if n is None:
                break
            r = self.ask(f"pick {n}")
        else:
            n = 0
        done = n is not None and r.get("category", "DEFAULTMODE") == "DEFAULTMODE"
        self.close()
        return done

    def company(self, where):
        """Before a trip: who comes along, and who stays and guards the house."""
        s = self.state()
        for c in self.mates(s):
            guards = c["mood"] == "Ignoring"  # so the game words it
            choice = self.judge("company", f"{self.about_us(s)}\n{c['name']}, a companion, holds {c['wields'] or 'nothing'}, health "
                                f"{self.bars(c['health'])} of 5, {c['mood']}. {'They guard the house now.' if guards else ''} "
                                f"The survivor is about to {where}.",
                                "Should the companion come along on this trip? Two fight and carry better than one, but a companion makes noise, "
                                "can be killed out there, and does not hide when told. At home they are safe behind locked doors, and eat.",
                                {"along": "they come along", "guard": "they stay and guard the house"}, "guard")
            if (choice == "guard") == guards:
                continue
            if self.order("Tell .* to guard" if choice == "guard" else "Tell .* to follow", c["name"]):
                self.say(f"{c['name']} {'guards the house' if choice == 'guard' else 'comes along'}")
            else:
                self.say(f"{c['name']} did not take the order to {choice}")

    def hand_on(self, c):
        """Open the menu of what to do with somebody who stands beside the survivor. @return whether it is open."""
        r = self.ask("act examine")
        if "menu" not in r and r.get("category") not in ("YESNO", "DEFAULTMODE", None):  # which of the tiles around
            r = self.ask(f"act {self.STEPS[c['dx'], c['dy']]}")
        if r.get("menu", {}).get("title", "").startswith("What to do with " + c["name"]):
            return True
        self.close()
        return False

    def swap_places(self):
        """Change places with the companion who stands in the way. @return whether it was done."""
        before = self.ask("state")
        for c in self.mates(before, 1):
            if self.hand_on(c):
                self.ask("pick Swap positions")
                self.close()
                if self.ask("state")["pos"] != before["pos"]:
                    return True
        return False

    def nurse(self):
        """Bandage companions who are hurt and near, when nothing hostile is about: they have little of their own."""
        s = self.state()
        self.welcome(s)
        for c in self.mates(s, 12):
            known, now = self.trips["people"][c["name"]], self.hours(s)
            if self.bars(c["health"]) >= 4.5 or 0 <= now - known.get("nursed", -99) < 6 or self.hostiles(s, 15) or self.carried_bandages() < 3:
                continue  # two stay for the survivor
            known["nursed"], bound = now, set()
            for _ in range(4):  # one wound each
                s = self.state()
                c = next((m for m in self.mates(s, 12) if m["name"] == c["name"]), None)
                if not c or self.carried_bandages() < 3:
                    break
                at = [s["pos"][0] + c["dx"], s["pos"][1] + c["dy"]]
                if c["dist"] > 1:
                    beside = sorted(((at[0] + dx, at[1] + dy) for dx, dy in self.STEPS if dx or dy),
                                    key=lambda q: max(abs(q[0] - s["pos"][0]), abs(q[1] - s["pos"][1])))
                    if not any(self.do(f"goto @{x},{y}")["ok"] for x, y in beside[:4]):
                        break
                    continue
                if not self.hand_on(c):
                    break
                r = self.ask("pick Use item on")
                for _ in range(12):
                    if "bandage" in str(r.get("highlighted")):
                        r = self.ask("act CONFIRM")
                        break
                    r = self.ask("key DOWN")
                hurt = [(float(m[2]) / float(m[3]), i, m[1]) for i, e in enumerate(r.get("menu", {}).get("entries", []))
                        if "(disabled)" not in e and (m := re.search(r"([a-z ]+?) +\S+ +(\d+)/(\d+)", e)) and m[1] not in bound]
                if not hurt:
                    self.close()
                    break
                _bad, n, part = min(hurt)  # a bandaged part stays on the list, a second one on it is wasted
                bound.add(part)
                done = self.activity(f"pick {n}", until="INVENTORY")  # the list of items comes up again
                self.close()
                if not done:
                    break
                self.say(f"bandaged {c['name']}, {part.strip()}")

    # --- skills

    def odds(self, s, foes, narrow=False):
        """The enemies' strength over ours; 1 is an even fight. In the open several at once hold, crush and
        surround, so a group is worth much more than its members; in a @p narrow place they come one by one."""
        group = sum(min(1, 15 / max(c["dist"], 1)) for c in foes)
        crowd = .7 if narrow else 1 + .25 * max(0, group - 1)
        pain = first_match([("mild", .95), ("moderate", .85), ("distract", .7), (".", .5)], s["pain"], 1)
        ours = 4.5 * self.worst_hp(s) / 5 * (.35 + .65 * self.bars(s["stamina"]) / 5) * pain * self.grip(s)
        first = min(foes, key=lambda c: c["dist"], default=None)
        blunt = bool(first and re.search(self.ARMOURED, first["name"], re.I) and re.search(self.BLADES, s["wielding"], re.I))
        harm = first.get("harm") if first else None  # the game's figure for this weapon on this enemy, armour taken off
        vain = 2 if blunt else 1 if harm is None else min(4, max(1, 1.5 / max(harm, .1)))
        return self.danger(foes) * crowd * vain / max(ours, .1)

    @staticmethod
    def grip(s):
        """What our blows are worth, 1 for a sound arm with a weapon. Pain takes the strength: a fist at strength 2
        does no harm at all, and 24 such blows at a zombie child were the end of him."""
        strength = min(1, s.get("lowered_stats", {}).get("str", 8) / 8)
        return max(.08, .5 * strength ** 1.5) if s["wielding"] == "nothing" else .4 + .6 * strength

    def weakness(self, s):
        """What the bars do not show: strength, pace and a weapon about to break."""
        low, text = s.get("lowered_stats", {}), ""
        if low.get("str", 8) <= 5:
            text += f" Pain or illness has the strength down to {low['str']} (8 is average)" + \
                (": bare-handed blows do no damage at all." if s["wielding"] == "nothing" and low["str"] <= 3 else ", blows are weak.")
        if s.get("speed", 100) < 75:
            text += f" The survivor moves and strikes at {s['speed']}% of the normal speed."
        if s.get("can_run") is False:
            text += " Running is not possible."
        for name, harm in {c["name"]: c["harm"] for c in s.get("creatures", []) if c["attitude"] == "hostile" and
                           c["dist"] <= 30 and c.get("harm", 9) < 1}.items():
            text += f" Blows with what is in hand do next to nothing to the {name} ({harm} damage per second)" + \
                (": points and edges slide off bones, a heavy blunt thing breaks them." if "skelet" in name else ".")
        if re.match(r"(\|\.|\\\.|\.)", s["wielding"]):
            text += " The weapon is close to breaking."
        elif s["wielding"].startswith("|\\"):
            text += " The weapon is worn and may snap in a long fight."
        return text

    @staticmethod
    def pace(foe):
        """How fast it is next to us at a walk: the game's own figure, or what it says about it in words."""
        if "pace" in foe:
            return foe["pace"]
        return first_match([("immobile", 0), ("much faster", 1.5), ("bit faster", 1.1), ("faster", 1.25),
                            ("as fast", 1), ("bit slower", .85), ("much slower", .45), ("slower", .7)],
                           foe.get("speed", ""), 1)

    HEARD = re.compile(r"You hear .*(moan|groan|grunt|wheez|gasp|shuffl|growl|shriek)", re.I)

    def unseen(self, s, foes):
        """How much stronger they are by those the dark still hides: heard just now, or likely in a built-up
        street. Where two are close at night, more are coming."""
        if not self.dark(s) or sum(c["dist"] <= 5 for c in foes) < 2:
            return 0
        x, y = (p // 24 for p in s["pos"][:2])
        town = sum(max(abs(x - bx), abs(y - by)) <= 2 for bx, by in self.built)
        return .2 * sum(bool(self.HEARD.search(m)) for m in self.messages[-8:]) + .05 * town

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
                lead = self.ahead_of(foes, x, y, 2 if run else 1)
                if lead > 0:
                    places.append((lead - .1 * far(px + x, py + y, *home), lead, px + x, py + y))
        places.sort(reverse=True)
        return [p[1:] for p in places[::max(1, len(places) // 40)][:5]]

    def ahead_of(self, foes, x, y, speed=1):
        """How far the nearest of them still is once we have walked to that offset."""
        return min(max(abs(x - c["dx"]), abs(y - c["dy"])) - max(abs(x), abs(y)) * self.pace(c) / speed for c in foes)

    BLOCKED = "#\"+ TFV$"  # walls, windows, shut doors, never seen, trees, furniture and vehicles nobody walks over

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

    fire_side = None  # while he cooks at a fire away from the store, that tile stands for it

    def base_tile(self):
        return self.fire_side or self.store_tile()

    def store_tile(self):
        return json.loads(self.base_file.read_text()) if self.base_file.exists() else None

    def den_tile(self):
        return json.loads(self.den_file.read_text()) if self.den_file.exists() else None

    def den(self):
        """Make this tile the place to rest and sleep: a small room without windows is best."""
        self.den_file.write_text(json.dumps(self.do("state")["pos"]))
        self.say("rests and sleeps here from now on")

    def to_den(self):
        """Go to the den if it is near, or else home, and shut the doors."""
        self.to_floor(self.den_tile() or self.base_tile())
        s = self.state()
        if self.stalked(s):  # the round of the other doors would lead to what waits out there
            den = self.den_tile()
            if not self.in_den(s) and den and den[2] == s["pos"][2] and max(abs(den[i] - s["pos"][i]) for i in (0, 1)) <= 30:
                self.steps_to(s, den, 60)
                s = self.state()
            if self.in_den(s):
                self.secure(2)
                return
        den = json.loads(self.den_file.read_text()) if self.den_file.exists() else self.base_tile()
        if den and den[2] == s["pos"][2] and 0 < max(abs(den[0] - s["pos"][0]), abs(den[1] - s["pos"][1])) <= 60:
            self.steps_to(s, den, 200)
        self.lock_up()
        self.secure(3 if self.den_file.exists() else 12)
        if den and self.do("state")["pos"] != den:
            self.steps_to(self.state(), den, 20)
            if self.in_den(self.state()):  # its own door, behind him
                self.secure(3)

    def door(self, at):
        """Remember that tile as a door of the house to the outside, to be found shut whenever he is in."""
        x, y = at.lstrip("@").split(",")
        doors = self.trips.setdefault("doors", [])
        if [int(x), int(y)] not in doors:
            doors.append([int(x), int(y)])
            self.trips_file.write_text(json.dumps(self.trips))

    gaps = set()  # frames without a door that nothing could be dragged into

    def lock_up(self):
        """Shut the doors to the outside, from within. What lies in the doorway is dragged off it first."""
        for x, y in self.trips.get("doors", []):
            s = self.state()
            px, py = s["pos"][:2]
            rx, ry = s["map_radius"]
            if max(abs(x - px), abs(y - py)) > min(rx, ry) or self.hostiles(s, 10):
                continue
            if s["map"][y - py + ry][x - px + rx] in "+F":  # shut, or something heavy stands in it
                continue
            why = self.shut(x, y, "open")
            if why == "still open" and self.clear_tile(x, y, (px, py)):
                why = self.shut(x, y, "open")
            s = self.state()  # an empty frame has nothing open in it, and lets everything in
            px, py = s["pos"][:2]
            there = [f["name"] for f in self.ask("look 2").get("features", []) if (px + f["dx"], py + f["dy"]) == (x, y)]
            if not why and abs(x - px) <= rx and abs(y - py) <= ry and s["map"][y - py + ry][x - px + rx] not in "+F" and \
                    not any("closed" in n for n in there):  # blood and slime on the map hide the door under them
                why = "no door left in the frame" + self.block(x, y)
                (self.gaps.add if "nothing to block" in why else self.gaps.discard)((x, y))
            else:
                self.gaps.discard((x, y))
            self.say(f"door to the outside @{x},{y}: {why or 'shut'}")
        if far := self.breach():
            if far != self.trips.get("breach"):
                self.say(f"the house stands open: one can walk from here to @{far[0]},{far[1]} without a door")
            self.trips["breach"] = far
        else:
            self.trips.pop("breach", None)

    def breach(self):
        """Where one gets outside from the base through a hole in the walls, all doors being shut; or None."""
        s, home = self.state(), self.base_tile()
        px, py = s["pos"][:2]
        rx, ry = s["map_radius"]
        if not home or home[2] != s["pos"][2] or max(abs(home[0] - px), abs(home[1] - py)) > 6:
            return None
        inside = self.spread(s, [(0, 0)])
        for x, y in inside:
            if max(abs(x), abs(y)) >= min(18, rx, ry) and s["map"][y + ry][x + rx] != " ":
                return [px + x, py + y]
        for f in self.ask("look 14 window").get("features", []):  # on the map one without glass looks like any other
            if re.search("empty window|window frame|broken", f["name"]) and \
                    any((f["dx"] + a, f["dy"] + b) in inside for a in (-1, 0, 1) for b in (-1, 0, 1)):
                return [px + f["dx"], py + f["dy"]]
        return None

    HEAVY = r"speaker cabinet|glass front cabinet|refrigerator|dresser|wardrobe|bookcase|locker|washing machine|clothes dryer|\bdryer|display rack|utility shelf"

    def block(self, x, y):
        """Drag the nearest thing that nobody climbs over into that gap; answers how it went."""
        s = self.state()
        px, py = s["pos"][:2]
        some = [f for f in self.do("look 12")["features"] if re.search(self.HEAVY, f["name"], re.I)
                and [px + f["dx"], py + f["dy"]] not in self.trips.get("doors", [])]  # that one fills a gap already
        if some:  # nothing is dragged onto a heap
            self.clear_tile(x, y, (px, py))
        for f in sorted(some, key=lambda f: ("cabinet" not in f["name"], abs(px + f["dx"] - x) + abs(py + f["dy"] - y)))[:4]:
            try:
                self.push(f"@{px + f['dx']},{py + f['dy']}", f"@{x},{y}")
                return f", blocked with the {f['name']}"
            except Stop as e:
                self.say(f"could not block it with the {f['name']}: {str(e)[:160]}")
        return " and nothing to block it with"

    def clear_tile(self, x, y, toward):
        """Drag everything on that tile three steps inward: a door does not shut on a heap."""
        for _ in range(6):
            if not self.do(f"goto @{x},{y}").get("ok"):
                return False
            here = [i for i in self.do("look 0")["items"] if (i["dx"], i["dy"]) == (0, 0)]
            if not here:
                return True
            word = re.search(r"\w[\w' -]*", re.sub(r"^\d+ x ", "", here[0]["names"][0])).group(0)
            self.ask("haul " + (word if len(here[0]["names"]) < 3 else "a"))
            self.ask(f"goto @{toward[0]},{toward[1]} 0 3")
            self.ask("haul")
        return False

    def steps_to(self, s, pos, steps):
        r = self.do(f"goto @{pos[0]},{pos[1]} 0 {steps}")
        self.refused = r.get("error", "") or r.get("stopped", "")
        return r["ok"] and r["pos"] != s["pos"]

    def steps_home(self, s, home, run=False):
        """Ten steps toward the house, by what is known of the ground from here."""
        px, py = s["pos"][:2]
        rx, ry = s["map_radius"]
        # far off or in the dark the game knows no way to the door: the tile on this map that is nearest to it
        # A diagonal step costs more than a straight one: counted alike, all ways south are equal, and he drifts
        # off to one side, once 60 tiles west into a gang. And not by where something bad was met, if another way is as good.
        now = self.hours(s)
        bad = {}
        for h in self.trips["hazards"]:
            bad[h[0], h[1]] = bad.get((h[0], h[1]), 0) + self.left(h, now)

        def far(x, y):
            a, b = sorted((abs(px + x - home[0]), abs(py + y - home[1])))
            at = (px + x) // 24, (py + y) // 24
            return b + .41 * a + (min(8, bad.get(at, 0)) if at not in ((px // 24, py // 24), (home[0] // 24, home[1] // 24)) else 0)

        nearest = sorted((far(x, y) + .4 * n, x, y)
                         for (x, y), n in self.spread(s, [(0, 0)]).items()
                         if 3 <= n <= 12 and s["map"][y + ry][x + rx] in ".`',!$")
        nearest = [min(some) for some in (  # one for each way to go, the best first
            [t for t in nearest if (t[1] > 2) - (t[1] < -2) == a and (t[2] > 2) - (t[2] < -2) == b]
            for a in (-1, 0, 1) for b in (-1, 0, 1)) if some]
        there = far(0, 0)
        nearest = sorted(t for t in nearest if t[0] - .4 * 12 < there)
        if run:
            self.do("act toggle_run")
        try:
            return self.steps_to(s, home, 10) or \
                any(self.steps_to(s, (px + x, py + y), 10) for _far, x, y in nearest[:4])
        finally:
            if run and self.ask("state")["move_mode"] == "run":
                self.ask("act toggle_run")

    WALKS = ("narrow_place", "over_fence", "indoors", "go_home", "walk_away", "run_away")
    held_pass = False  # in a doorway, with a single enemy
    SHUT_OUT = r"amalgamation|wasp|dermatik|\bbee\b"

    def shut_out(self, post):
        """In and the door shut: these are too quick and hard to hit, but no door gives way to them."""
        for _ in range(20):
            s = self.state()
            if s["pos"] == post or not self.steps_to(s, post, 15):
                break
            if self.hostiles(s, 1):
                self.fight(2)
        self.secure(6)
        self.say("shut the door on them")

    def shelter(self, s):
        """The nearest door with room behind it, as (steps, door, the tile behind), or None."""
        rx, ry = s["map_radius"]
        steps, best = self.spread(s, [(0, 0)]), None
        px, py = s["pos"][:2]
        doors = self.ask("look 9 door").get("features", [])
        if (den := self.den_tile()) and den[2] == s["pos"][2]:  # a room of its own, without windows
            at = den[0] - px, den[1] - py
            frame = [f for f in doors if re.search(r"\bdoor", f["name"]) and max(abs(f["dx"] - at[0]), abs(f["dy"] - at[1])) <= 2]
            if not frame:  # round a corner or in the dark the door is not seen, but the map remembers it
                frame = [{"dx": at[0] + x, "dy": at[1] + y, "name": "open"} for x in range(-2, 3) for y in range(-2, 3)
                         if abs(at[0] + x) <= rx and abs(at[1] + y) <= ry and s["map"][at[1] + y + ry][at[0] + x + rx] in "+'"]
            if 0 < steps.get(at, 99) <= 12 and len(frame) == 1 and \
                    all(max(abs(c["dx"] - at[0]), abs(c["dy"] - at[1])) > 1 for c in s["creatures"]):
                return steps[at], (px + frame[0]["dx"], py + frame[0]["dy"], frame[0]["name"]), tuple(den[:2])
        for f in doors:
            x, y = f["dx"], f["dy"]
            if not re.search(r"\bdoor", f["name"], re.I) or re.search("lock|garage|glass|broken|frame", f["name"], re.I):
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                front, behind = (x + dx, y + dy), (x - dx, y - dy)
                n = steps.get(front, 99)
                if n <= 7 and (not best or n + 2 < best[0]) and max(map(abs, behind)) <= min(rx, ry) and \
                        s["map"][behind[1] + ry][behind[0] + rx] in ".`',!$ ":
                    best = n + 2, (px + x, py + y, f["name"]), (px + behind[0], py + behind[1])
        return best

    def open_door(self, s, foes):
        """An open door next to us that has all of @p foes on its other side, or None."""
        px, py = s["pos"][:2]
        for f in self.ask("look 1 open").get("features", []):
            x, y = f["dx"], f["dy"]
            if re.search(r"\bdoor", f["name"]) and abs(x) + abs(y) == 1 and \
                    all((c["dx"], c["dy"]) != (x, y) and c["dx"] * x + c["dy"] * y > 1 for c in foes):
                return px + x, py + y, f["name"]
        return None

    def go_in(self, door, behind):
        """Through that door, and shut it at once. Not tried again soon if it fails: what came in with us has to be fought."""
        before, self.sheltered = self.sheltered, self.hours(self.state())
        if not self.steps_to(self.state(), behind, 12):
            return False
        s = self.state()
        if s["pos"][:2] == list(behind) and not any((s["pos"][0] + c["dx"], s["pos"][1] + c["dy"]) == door[:2]
                                                    for c in self.hostiles(s, 2)):
            if not self.shut(*door):
                self.sheltered = before
                return True
        return False

    def pressed(self, foes):
        """Only quick ones are close: they bite at every step of a retreat, so stand and strike them first."""
        close = [c for c in foes if c["dist"] <= 8]
        return any(self.pace(c) >= 1.25 for c in close) and all(self.pace(c) >= 1.25 for c in close)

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

    BLADES = r"knife|cleaver|machete|sword|dagger|hatchet"  # as good as nothing against armour
    BROKEN = r"no handle|broken"
    ARMOURED = r"\bcop\b|hazmat|fireman|firefighter|soldier|swat|guard|skelet|armou?red|hulk|brute|riot|armor|bio-op|pupating"

    def suit(self, foes):
        """The right weapon in hand for what comes: a blade does nothing to armour, a bar costs breath."""
        first = min(foes, key=lambda c: c["dist"])
        hard = first.get("harm", 9) < 1 if "harm" in first else bool(re.search(self.ARMOURED, first["name"], re.I))
        hard = hard or \
            self.shrugged.get(first["name"], 0) >= (3 if self.pace(first) < 1.15 else 6)  # slow blows miss the quick ones
        s = self.do("state")
        before = s["wielding"]
        # a knife without its handle, or blow after blow without harm: any change is better, also among many
        broken = bool(re.search(self.BROKEN, before))
        tired = self.heavy and self.bars(s["stamina"]) < 2
        if broken or self.useless >= 3:
            hard, self.useless = hard or not broken, 0
        elif tired:
            pass  # blows without breath are slow and weak
        elif hard == self.against or sum(c["dist"] <= 4 for c in foes) > 1 or \
                0 <= self.hours(s) - self.changed < .1:  # else it costs more than it gives; not to and fro in one fight
            return
        self.against = hard
        self.arm(hard, tired)
        after = self.do("state")["wielding"]
        if after != before:
            self.dropped[before] = s["pos"]
            self.changed = self.hours(s)
            self.say(f"{before} -> {after} for the {first['name']}")

    def arm(self, hard=False, tired=False):
        """Take up the best weapon in reach, by the figures that the game shows for it. The strongest blows win
        while there is breath: a full one is enough for two or three of them with a heavy bar. @p tired wants the
        light weapon."""
        best = []
        for text in self.ask("gear").get("weapons", []):
            m = re.match(r"(.*) \((wielded|carried|nearby)\): .*Vs. Agile ([\d.]+), Vs. Armored ([\d.]+), .*?([\d.]+)% of stamina", text)
            if m and not re.search("stun gun|" + self.BROKEN, m[1]):  # breath runs out long before the enemies do
                agile, armoured, cost = (float(n) for n in m.groups()[2:])
                # a kitchen blade cuts bare skin well and does nothing at all to a shell or a uniform
                good = armoured if hard else .8 * agile + .4 * armoured
                if hard and (real := re.search(r"against the .*? here ([\d.]+)", text)):  # its own armour: bones turn a spear, not a club
                    good = float(real[1])
                best.append((good / ((2 if tired else 30) + cost), m[1], m[2], cost))
        # a change costs time and leaves the old one lying about: only for something clearly better
        mine = max((b[0] for b in best if b[2] == "wielded"), default=0)
        house = self.base_tile() and not self.away(self.ask("state"))  # there the better one may lie beside the stove
        best = [b for b in best if b[2] == "wielded" or b[0] > (1.1 if house else 1.3) * mine and
                (hard or not mine or house or b[2] == "carried")]
        for _score, weapon, where, cost in sorted(best, reverse=True)[:4]:
            if where == "wielded" or self.wield(weapon):
                self.heavy = cost > 3
                return True
        return False

    def spare(self):
        """Before a trip: something against pain, and a second weapon that fits a pocket. A spear that snaps in a
        fight leaves bare hands."""
        if not re.search("|".join(self.PILLS), str(self.ask("inv").get("inventory"))):  # pain halves his strength and his pace
            any(self.ask(f"take 4 {pill}").get("ok") for pill in self.PILLS)
        found = []
        for text in self.ask("gear").get("weapons", []):
            m = re.match(r"(.*) \((wielded|carried|nearby)\): .*Vs. Agile ([\d.]+), .*?(\d+) moves", text)
            if m and m[2] != "wielded" and float(m[3]) >= 1.5 and int(m[4]) <= 90 and not re.search(self.BROKEN, m[1]):
                if m[2] == "carried":
                    self.trips["spare"] = m[1]
                    return
                found.append((float(m[3]), m[1]))
        for _score, weapon in sorted(found, reverse=True)[:4]:
            if self.ask(f"take {weapon}").get("ok"):
                self.trips["spare"] = weapon
                self.say("a spare weapon in the pocket: " + weapon)
                return

    BULKY = r"bag|pack|purse|makeshift sling|respirator|gauntlet|\bheels\b"

    def lighten(self, but=None):
        """Put down what is in the way in a fight. @return the names of it."""
        names = []
        for text in self.ask("gear").get("worn", []):
            m = re.match(r"\W*(.*?)(?: \(pair\))?(?: > .*)?: encumbrance (\d+),", text)
            name = re.sub(r" \(.*", "", m[1]) if m else ""  # "backpack (filthy)": any other filthy bag would answer to that
            if m and re.search(self.BULKY, name) and int(m[2]) >= 3 and but not in (name, m[1]) and name not in names:
                names.append(name)
        if names:
            if self.base_tile() == list(self.state()["pos"]):  # inside a bag nobody counts it, or finds it when thirsty
                inside = [n for line in self.ask("inv").get("inventory", []) for bag in names if f"{bag} > " in line
                          for n in line.split("]: ", 1)[-1].split(", ")]
                wet = [re.sub(r"^\d+ x |⁺", "", n) for n in inside if re.search(r"> .*(water|juice|milk|cola|soda)", n)]
                if stock := wet + self.food_among([n for n in inside if re.sub(r"^\d+ x |⁺", "", n) not in wet]):
                    self.do("drop " + ", ".join("20 " + re.sub(r"^\d+ x |⁺", "", n) for n in stock))
            self.do("drop " + ", ".join(names))
            self.say("put down: " + ", ".join(names))
        return names

    def wear_bag(self):
        """Before a trip: the best bag that lies here, unless one is worn already, and the armour."""
        self.armour()
        if any(BAG.search(text.split(" > ")[0]) for text in self.ask("gear").get("worn", [])):
            return
        lying = {m[0].lower() for item in self.do("look 2")["items"] for name in item["names"]
                 if (m := BAG.search(name.split(" > ")[0]))}
        for bag in BAG.pattern.split("|"):  # in order, the home-made one last
            if bag in lying and self.activity("wear " + bag):
                return

    def protection(self, name):
        """What the game's own description of a piece of clothing says about it, in a line."""
        info = self.do("info " + name).get("info", "")
        keep = re.findall(r"^ *((?:Covers|Total Coverage|Encumbrance|Warmth|Weight|Protection for|Bash|Cut|\d+%?: The).*)$",
                          info, re.M)
        return "; ".join(dict.fromkeys(keep))[:700]

    ARMOUR = {"head": (r"helmet", r"helmet|hard hat"), "chest": (r"ballistic vest|plate carrier", r"ballistic vest|plate carrier")}

    def armour(self):
        """Before a trip: helmet and vest from the store, each weighed once by the model with the game's figures."""
        worn = " ".join(t.split(" > ")[0].split(": enc")[0] for t in self.ask("gear").get("worn", [])).lower()
        fitted = self.trips.setdefault("fitted", {})
        for part, (good, cover) in self.ARMOUR.items():
            if re.search(cover, worn):
                continue
            lying = {self.short(name.split(" > ")[0]) for item in self.do("look 1")["items"] for name in item["names"]
                     if re.search(good, name.split(" > ")[0], re.I)}
            sheets = {name: self.protection(name) for name in sorted(lying)}
            if not sheets:
                continue
            known = fitted.get(part)
            if known not in sheets and known != "none":
                options = {f"wear_{i}": f"{name}: {sheet}" for i, (name, sheet) in enumerate(sheets.items(), 1)}
                picked = self.judge(
                    "gear", f"{self.describe(self.do('state'), [])} Nothing hard protects the {part} on trips. The figures are the "
                    "game's: Bash and Cut are taken off every blow that lands on a covered spot; the dead hit for about "
                    "5 to 20. Encumbrance of the chest over 20 slows blows, that of the head alone does no harm, that of "
                    "the mouth over 20 costs breath; warmth makes the summer heat worse.",
                    f"What should the survivor wear on the {part}?", options | {"none": "nothing there"}, next(iter(options)))
                fitted = self.trips.setdefault("fitted", {})  # asking reads the file anew
                known = fitted[part] = options.get(picked, "none").split(": ")[0]
                self.trips_file.write_text(json.dumps(self.trips))
            if known != "none" and self.activity("wear " + known):
                self.say(f"wearing the {known}")

    def uncovered(self):
        """The parts of the body that nothing protects yet."""
        worn = " ".join(text.split(" > ")[0].split(": enc")[0] for text in self.ask("gear").get("worn", [])).lower()
        return {part for part, (_good, cover) in CLOTHES.items() if not re.search(cover, worn)}

    @staticmethod
    def dresses(name, bare):
        """The bare part that this thing would cover; what the dead wore is filthy and makes wounds fester."""
        if "filthy" in name or "corpse" in name or " > " in name:
            return None
        return next((part for part in bare if re.search(CLOTHES[part][0], name, re.I)), None)

    def dead_weight(self, s):
        """Whoever is hurt cannot walk off under much steel: each
        heavy thing worn is thought over once, by the model."""
        weighed = self.trips.setdefault("weighed", {})
        home, pos = self.base_tile(), s["pos"]
        if not home or home[2] != pos[2] or max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) > 15 or self.hostiles(s, 15):
            return
        for text in self.ask("gear").get("worn", []):
            m = re.match(r"\W*(.*?)(?: \(pair\))?(?: \([^)]*\))*(?: > .*)?: encumbrance (\d+), ([\d.]+) kg", text)
            if not m or float(m[3]) < 3.5 or m[1] in weighed or re.search(self.BULKY + "|belt|holster|coat|jacket", m[1]):
                continue
            verdict = self.judge(
                "gear", f"{self.describe(s, [])} Speed {s.get('speed')} (100 is healthy). Worn: {text}. The game says of it: "
                f"{self.protection(m[1])}. Bash and Cut are taken off every blow that lands on a covered spot; the dead hit "
                "for about 5 to 20. When the survivor is hurt, strength falls and every kilogram costs breath.",
                f"Should the survivor go on wearing the {m[1]}, or leave it at home?",
                {"wear": "go on wearing it, it protects against what is met here", "leave": "leave it in the house"}, "wear")
            weighed = self.trips.setdefault("weighed", {})  # asking reads the file anew
            weighed[m[1]] = verdict
            if verdict == "leave":
                self.at_base()
                self.do(f"drop {m[1]}")
                self.say(f"left at home as dead weight: {m[1]}, {m[3]} kg")
            self.trips_file.write_text(json.dumps(self.trips))

    def wield(self, weapon):
        """Take the weapon in hand; the one held before goes to its holster or bag, else to the ground."""
        if self.plain(self.do("state")["wielding"]).lower() == self.plain(weapon).lower():
            return True  # asked again the game would put it away
        r = self.ask("wield " + weapon)
        if "within reach" in r.get("error", "") and not self.hostiles(self.do("state"), 30):  # a few steps away in the same house
            look, name = self.do("look 12"), self.plain(weapon)
            spots = [(max(abs(i["dx"]), abs(i["dy"])), look["center"][0] + i["dx"], look["center"][1] + i["dy"])
                     for i in look["items"] if any(self.plain(n) == name for n in i["names"])]
            if spots and self.do("goto @{},{} 1".format(*min(spots)[1:])).get("ok"):
                r = self.ask("wield " + weapon)
        entries = [re.sub(r"^>? *\d+: ", "", e) for e in r.get("menu", {}).get("entries", []) if "(disabled)" not in e]
        put = next((e for start in ("Store in ++", "Store", "Drop") for e in entries if e.startswith(start)), None)
        if put:
            self.do("pick " + put.split("|")[0].strip())
        elif entries:
            self.ask("act QUIT")
        return weapon.lower() in self.do("state")["wielding"].lower()

    def guns(self):
        """The guns at hand with rounds in them: [(rounds, name)], the one in hand first, then the fullest."""
        text = "\n".join(self.ask("inv rounds").get("inventory", []))
        found = [(text[max(0, m.start() - 1):m.start(1)].strip().endswith("wielding"), int(m[2]), self.plain(m[1].strip()))
                 for m in re.finditer(r"(?:^ *wielding|^|[>,:]) *([^>,:\[\]\n]+?) \[(\d+)/\d+ rounds\](?!: \d+ x (?:\w+ )?batter)", text, re.M)]  # a watch has "rounds" too
        for m in re.finditer(r"^ *(wielding)? *([^>,:\[\]\n]*\b(cross)?bow)\b[^\[\n]*\[\d+ rounds\]", text, re.M):  # strung for each shot, from the quiver
            found.append((bool(m[1]), sum(int(n) for n in re.findall(rf"(\d+) x [^,>\n]*{'bolt' if m[3] else 'arrow'}", text)), self.plain(m[2].strip())))
        return [(n, name) for _, n, name in sorted(found, reverse=True) if n and not re.search("magazine|speedloader|belt", name)]

    QUIET = re.compile(r"bow\b", re.I)

    def armoury(self):
        """What belongs to the guns that can shoot: an empty one is dead weight until rounds for it are found."""
        text = "\n".join(self.ask("inv").get("inventory", []))
        return sorted({name for _n, name in self.guns()} |
                      {re.sub(r"^\d+ (?:x )?", "", m) for m in re.findall(r"(?:\d+ x )?[\w./ -]*(?:magazine|9x19mm|5\.56x45mm|\.223 Rem|\.4[045] )[^,>\[\]⁺]*", text)
                       for m in [m.strip()] if "box" not in m} |
                      (set(re.findall(r"\d+ x ([^,>:\[\]\n]*\b(?:arrow|bolt))\b", text)) if self.QUIET.search(text) else set()))  # they stay in the quiver

    AFAR = re.compile("boomer|bloated|gas|acid|spitter|corrosive|shocker|necro|hulk|brute|grabber|grappler|smoker|feral|soldier|turret", re.I)

    def worth_a_bullet(self, s, foes, odds, guns):
        """What speaks for and against a shot: rounds are few and a bang is heard by the whole street; some must never come close."""
        rounds, hp = sum(n for n, _ in guns), self.worst_hp(s)
        quiet = bool(guns and self.QUIET.search(guns[0][1]))
        said = [f"Shoot or strike? {rounds} arrows are in the quiver, for {len(foes)} of them; a shot is quiet, most arrows can be picked up again, "
                "and every shot teaches; weak bows take many hits." if quiet else
                f"Shoot or strike? {rounds} rounds are loaded, for {len(foes)} of them; one of the dead takes two to five hits, and rounds are hard to find."]
        never = sorted({c["name"] for c in foes if self.AFAR.search(c["name"])})
        if never:
            said.append(f"The {' and '.join(never)} does its worst up close or from afar: a good one to shoot before it gets there.")
        elif not quiet and odds <= .5 and hp >= 3 and self.bars(s["stamina"]) >= 2.5:
            said.append("They are weak against him: blows are enough, and the rounds are saved for what is strong.")
        elif odds > 1:
            said.append("They are stronger than he is with blows: this is what the rounds are kept for, unless he can simply get away.")
        at, now = [p // 24 for p in s["pos"][:2]], self.hours(s)
        near = [h for h in self.trips["hazards"] if max(abs(h[0] - at[0]), abs(h[1] - at[1])) <= 3 and now - h[3] < 24 * 10 and h[4] != "died here"]
        if quiet:
            return " " + " ".join(said)
        if near:
            said.append("Within earshot of a shot were seen lately: " + ", ".join(
                f"{h[4]} {24 * max(abs(h[0] - at[0]), abs(h[1] - at[1]))} m off" for h in sorted(near, key=lambda h: -h[2])[:4]) + "; the bang may bring them.")
        else:
            said.append("Nothing else dangerous was seen lately within earshot.")
        if not self.away(s):
            said.append("This is his own house: a shot calls the neighbourhood to his door.")
        return " " + " ".join(said)

    AIMED = {"Current": "FIRE", "Regular": "AIMED_SHOT", "Careful": "CAREFUL_SHOT", "Precise": "PRECISE_SHOT"}

    def aims(self):
        """What the aiming window says: {mode: (moves it takes, per cent to hit, its own words)}. Looking costs no time.
        Empty when nothing can be shot at from here."""
        r = self.ask("act fire")
        if r.get("category") != "TARGET":
            if r.get("category") not in ("DEFAULTMODE", None):
                self.ask("act QUIT")
            return {}, ""
        text = "\n".join(line for w in self.ask("screen").get("windows", []) for line in w["lines"])
        self.ask("act QUIT")
        target = re.search(r"Target: *([^\n|]+)", text)
        found = {}
        for m in re.finditer(r"\] *(\w+) Aim *\| *Moves to fire: *(\d+)[^\n]*\n((?:(?!\[)[^\n]*\n)+)", text):
            miss = re.search(r"Miss: *(\d+)%", m[3])
            if miss and m[1] in self.AIMED:
                found[m[1]] = (int(m[2]), 100 - int(miss[1]), " ".join(re.findall(r"\w+: *\d+%", m[3])))
        return found, target[1].strip() if target else ""

    def shoot(self, mode):
        """One shot, aimed as long as the mode asks; broken off when something comes close."""
        r = self.ask("act fire")
        if r.get("category") != "TARGET":
            self.ask("act QUIT")
            return False
        r = self.ask("act " + self.AIMED[mode])
        for _ in range(8):
            where = r.get("category")
            if where == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
                r = self.ask("act IGNORE")
            elif where == "TARGET":  # shot, and the window is back for the next one
                self.ask("act QUIT")
                break
            elif where == "DEFAULTMODE":
                break
            else:
                r = self.ask("act QUIT")
        self.shots += 1
        return True

    @staticmethod
    def plain(name):
        """The name without the marks for wear, which a fight changes."""
        return re.sub(r"^(?:[|\\/.+]+\s)+", "", name)  # the game puts a hard space there

    def recover(self, weapon):
        """Fetch the weapon that a fight took out of the hands; no weapon is worth going back hurt for."""
        s = self.do("state")
        if s["wielding"] != "nothing" and (self.unfit(s) or self.worst_hp(s) < 3.5 or self.hostiles(s, 15)):
            self.say(f"left behind for now: {weapon}")
            return False
        look = self.ask(f"look 25 {weapon}")
        places = [(look["center"][0] + i["dx"], look["center"][1] + i["dy"]) for i in look.get("items", [])]
        if weapon in self.dropped:  # in the dark it is out of sight
            places.insert(0, tuple(self.dropped.pop(weapon)[:2]))
        for x, y in places:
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

    def shied_from(self, foes):
        """What the decider cannot know from one look: that this one was there before, and let him go."""
        times = [d for name, d in self.shied if name == foes[0]["name"]]
        return (f"\nEarlier on this same way the survivor already turned back {len(times)} times from a {foes[0]['name']} "
                f"(at {', '.join(map(str, times[-5:]))} m), and it did not come after them; each time the way began anew."
                if len(times) > 1 else "")

    def fight(self, within=20):
        """Whoever fights indoors in the dark hits little: there the light is on for as long as it lasts."""
        dark = not self.torch
        try:
            return self.fight_on(within)
        finally:
            if dark and self.torch:
                self.flashlight(False)

    def fight_on(self, within):
        """The decider picks every move, out of those that are possible right now."""
        lamp = False
        first = len(self.messages)
        moves, useless = [], set()
        armed = True  # until the bags were searched for a loaded gun
        unarmed = False  # there is no weapon that these hands can hold
        weapon = None
        bags, bags_at = [], None
        lurking, unseen = False, 0
        gas = "tear gas sprayer" in " ".join(self.ask("inv tear").get("inventory", []))
        stunner = "stun gun" in " ".join(self.ask("inv stun gun").get("inventory", []))
        sprayed = {}  # name: the turn it got the gas
        ignored, last = 0, 99  # waits in a row in which nothing came closer
        orders = []  # the next moves, as answered by whoever watches
        asked, asked_hp = -9, None  # the move of the last such question, and the health then
        self.asked_limb = self.worst_limb(self.state())
        dents = []  # health of the nearest one, turn by turn: blows that change nothing are given up
        for _ in range(400):
            s = self.state()
            foes = sorted(self.hostiles(s), key=lambda c: c["dist"])
            if not foes and lurking and unseen < 15:  # darts out of sight between its bites, and comes back
                unseen += 1
                self.do("act pause")
                continue
            if not foes or foes[0]["dist"] > within:
                break
            if not lamp and not self.torch and not s["outside"] and foes[0]["dist"] <= 6 and self.dark(s, -0.5):
                lamp = True
                self.flashlight(True)
                continue
            lurking, unseen = foes[0]["dist"] <= 4 and self.pace(foes[0]) >= 1.25, 0
            self.stalked(s)
            closer, last, nearest = foes[0]["dist"] < last, foes[0]["dist"], foes[0]["name"]
            ignored = ignored + 1 if moves[-1:] == ["wait"] and not closer else 0
            # far off it has not noticed us; nearer, water or a fence is between us, if it stays put that long
            if ignored >= (3 if last > 8 else 8) and last > 1 and self.bars(s["stamina"]) >= 4:
                self.say(f"left alone: {foes[0]['name']} {last} m away does not come")
                self.guarded(s, foes[0])
                if bags:
                    self.fetch(bags, bags_at, min(12, last - 1))
                return "alone"
            if s["wielding"] != "nothing":
                weapon = weapon or s["wielding"]
            elif weapon and not unarmed and moves[-1:] != ["take_weapon"]:
                if self.lost != weapon:
                    self.say(f"the {weapon} is out of our hands: " + " ".join(self.messages[-3:])[:200])
                self.lost = weapon
            # not for one far off: most never come, and the bags must be fetched again
            # and not for one a step or two away: it takes hold while the hands are at the straps
            if bags_at is None and not {"break_free", *self.WALKS} & set(moves) and 3 <= foes[0]["dist"] <= 7 and (foes[0]["dist"] - 1) / max(.1, self.pace(foes[0])) >= 2:
                bags_at = s["pos"]
                if bags := self.lighten():
                    continue
            if foes[0]["dist"] <= 5 and s["wielding"] != "nothing" and not re.search(GUN, s["wielding"], re.I):
                self.suit(foes)
            near = [c for c in foes if c["dist"] <= 1]
            crawls = any("leg" in k and self.bars(v) == 0 for k, v in s["hp"].items())  # getting up only fails
            gripped = set(re.findall(r"Grabbed \(([\w ]+)\)", str(s["effects"])))
            held = crawls or "Grabbed" in str(s["effects"])
            # a held hand drops the weapon and a held head gets no air; any step or pause tries to break loose
            choked = not crawls and any(re.search("hand|arm|head", g) for g in gripped)
            pressed = self.pressed(foes)
            sides, gap = self.narrow(s, foes)
            self.held_pass = sides <= 1 and len(foes) == 1
            hidden = self.unseen(s, foes)
            odds, breath = self.odds(s, foes, sides <= 1) + hidden, self.bars(s["stamina"])
            options, act, near_by = {}, {}, False

            def offer(key, text, call):
                if key not in useless:
                    options[key], act[key] = text, call
            for i, c in enumerate(near):
                offer(f"hit_{i + 1}", f"strike the {c['name']} next to you, its health is "
                      f"{self.bars(c['health'])} of 5", lambda c=c: self.strike(c))
            for i, c in enumerate(near if gas else []):
                if re.search(self.BREATHES, c["name"], re.I) and len(moves) - sprayed.get(c["name"], -9) > 5:
                    offer(f"spray_{i + 1}", f"tear gas in the face of the {c['name']}: it loses five seconds and may go "
                          "blind, for two seconds of yours", lambda c=c: self.spray(c))
            for i, c in enumerate(near if stunner else []):
                if self.shrugged.get(c["name"], 0) >= 2 or re.search(self.ARMORED, c["name"], re.I):
                    offer(f"zap_{i + 1}", f"the stun gun on the {c['name']}: armor that shrugs off blows does not help it, "
                          "and it is stunned for a moment; often misses when hands are clumsy from pain", lambda c=c: self.zap(c))
            if held and not crawls:
                tries = [m for m in self.messages[first:] if re.search(r"^You (try to )?break the grab", m)]
                lost = sum("but fail" in m for m in tries)
                offer("break_free", "spend a turn to break loose from what holds you" +
                      (f", which failed {lost} of {len(tries)} times in this fight" if tries else ", it works two times in five") +
                      ("; they are faster and take hold again at once" if any(self.pace(c) >= 1.25 for c in near) else "") +
                      "; blows are possible while held; held hands can drop the weapon and a held head gets no air",
                      lambda: self.do("act pause")["ok"])
            guns = self.guns() if armed and foes[0]["dist"] <= 15 else []
            armed = bool(guns) or foes[0]["dist"] > 15
            in_hand = bool(guns) and self.plain(guns[0][1]) in self.plain(s["wielding"])
            aims, aimed_at = self.aims() if in_hand and not crawls else ({}, "")
            best_aim = max((a[1] for a in aims.values()), default=0)
            for mode, (cost, chance, words) in sorted(aims.items(), key=lambda a: a[1]):
                if chance >= 5:
                    offer(f"shoot_{mode.lower()}", f"fire the {guns[0][1]} at the {aimed_at or foes[0]['name']}, {cost / max(30, s['speed']):.1f} "
                          f"seconds with the aiming, {chance}% to hit ({words}); {guns[0][0]} rounds left; "
                          + ("quiet, and the arrow can often be used again" if self.QUIET.search(guns[0][1]) else "the bang is heard far around"),
                          lambda mode=mode: self.shoot(mode))
            if guns and not in_hand and not near and not held and not crawls and foes[0]["dist"] >= 3 and \
                    (foes[0]["dist"] - 1) / max(.1, self.pace(foes[0])) >= 3:
                offer("draw_gun", f"take the {guns[0][1]} in hand, {guns[0][0]} rounds in it, to shoot while they come"
                      f"{'' if s['wielding'] == 'nothing' else '; what is in hand now is put away or laid down here'}", lambda: self.wield(guns[0][1]))
            if in_hand and weapon and self.plain(weapon) != self.plain(s["wielding"]) and not held and "take_weapon" not in useless and \
                    self.ask(f"look 1 {self.plain(weapon)}").get("items"):
                near_by = True
                offer("take_weapon", f"put the gun away and take up your {weapon}, it lies at your feet: the better one when they are next to "
                      "you; whoever walks off leaves it behind", lambda: self.wield(self.plain(weapon)))
            elif s["wielding"] == "nothing" and not unarmed:
                near_by = bool(weapon and self.ask(f"look 1 {weapon}").get("items"))
                offer("take_weapon", f"spend a turn to pick up your own {weapon}, it lies at your feet; whoever walks "
                      "off leaves it behind" if near_by else
                      "spend a turn to take up a weapon, bare hands do little", self.arm)
            if not near:
                offer("wait", "stand still, turned to them, and strike when they come; it cannot be outrun" if pressed else
                      "stand still to catch breath and let them come, so that the first blow is yours",
                      lambda: self.wait(foes))
                if (2 < foes[0]["dist"] <= 12 or ignored > 2) and not crawls:  # at 2 m, waiting gives the first blow and climbs no window
                    offer("approach", f"walk up to the {foes[0]['name']}, {foes[0]['dist']} m away",
                          lambda: self.do(f"goto {foes[0]['dx']} {foes[0]['dy']} 1 3")["ok"])
            if not crawls and gap:
                offer("narrow_place", f"{gap[0]} steps to a narrow place where only one of them can reach you at a "
                      "time", lambda: self.steps_to(s, gap[1:], 15))
            if all(re.search(self.SHUT_OUT, c["name"], re.I) for c in foes[:3]) and (door := self.open_door(s, foes)):
                offer("shut_door", "shut the open door next to you, with all of them on the other side: they cannot open "
                      "doors", lambda: not self.shut(*door))
            elif not crawls and pressed and any(re.search(self.SHUT_OUT, c["name"]) for c in foes) and \
                    not 0 <= self.hours(s) - self.sheltered < .5 and \
                    (door := self.shelter(s)):
                offer("indoors", f"{door[0]} steps through a door, and shut it: it cannot open doors",
                      lambda: self.go_in(*door[1:]))
            if not crawls and not held and not near and foes[0]["dist"] <= 20 and (fence := self.fence_out(s, foes)):
                offer("over_fence", f"{fence[0]} steps to a chain link fence and climb it, some five seconds in all: most of the "
                      "dead cannot climb, they have to break it or go around, and it gives a long lead",
                      lambda: self.climb_over(*fence[1:]))
            # nobody outruns the quick ones, but they can be led away from the rest and fought alone
            slow = [c for c in foes if self.pace(c) < 1.25] or foes
            quick = [c for c in foes if c not in slow]
            # noise in the open draws ever more of them; whoever stands there until the breath is gone is held and dies.
            # On the move the slow ones fall behind, and the few quick ones are met alone.
            met = len(foes) + sum(bool(re.search(r"\bdies\b|kill|destroy", m)) for m in self.messages[first:])
            swarm = sides > 1 and met >= 4 and 1.5 <= breath <= 3.5
            dents = (dents + [((foes[0]["name"], met - len(foes)), self.bars(foes[0]["health"]))])[-11:]  # the next of its kind is another one
            futile = len(dents) == 11 and len({d[0] for d in dents}) == 1 and dents[-1][1] >= dents[0][1] and \
                sum(m.startswith("hit") for m in moves[-10:]) >= 7
            if not crawls and (not pressed or swarm or futile):
                places = self.way_out(s, slow)
                home = self.base_tile()
                if home and home[2] == s["pos"][2] and 3 < max(
                        abs(home[0] - s["pos"][0]), abs(home[1] - s["pos"][1])) <= 200 and \
                        self.ahead_of(slow, *(max(-6, min(6, home[i] - s["pos"][i])) for i in (0, 1))) > 0:
                    offer("go_home", f"ten steps toward the house, {max(abs(home[0] - s['pos'][0]), abs(home[1] - s['pos'][1]))} "
                          "m away; its walls and doors slow them down, few can reach you there at once",
                          lambda: self.steps_home(s, home, breath >= 2.5 and (foes[0]["dist"] <= 8 or any(
                              self.pace(c) >= 1.25 or "feral" in c["name"] for c in foes if c["dist"] <= 30))))
                if places:
                    offer("walk_away", f"six steps away at a walk, ending {places[0][0]:.0f} m ahead of {'the slow ones' if quick else 'them'}; "
                          "breath comes back slowly" + (f"; the {close[0]['name']} keeps up with a walk and takes hold again"
                                                        if (close := [c for c in foes if c["dist"] <= 3 and self.pace(c) >= .6]) else ""),
                          lambda: self.leave(s, places))
                fast = self.way_out(s, slow, True) if breath >= 1.5 and s.get("can_run", True) else []
                if fast:
                    offer("run_away", f"six steps away at a run, ending {fast[0][0]:.0f} m ahead of them; "
                          "costs breath", lambda: self.leave(s, fast, True))
            if self.aim and foes[0]["dist"] > 6 and not held and not crawls and not self.sore_abroad(s):
                offer("carry_on", f"take no further notice of them and go on {self.aim}", lambda: True)
            stance, fresh = self.encounter(s, foes, options, odds) if options else (None, False)
            # what crawls is passed by on the way out: for it, the errand is not broken off at the front door
            plods = bool(self.aim) and not re.search(r"\b(home|house)\b", self.aim) and all(self.pace(c) < .5 for c in foes)
            if fresh:  # the answer may have taken a while, and moves by hand
                continue
            every = dict(options)
            getting_out = self.LEAVING & set(options)
            for k in list(options):
                if stance == "leave" and getting_out and re.match("hit|zap|shoot|draw|wait|approach|narrow" + (
                        "" if plods else "|carry_on") + ("" if near_by else "|take_weapon"), k) or \
                        stance == "fight" and k == "carry_on" or stance == "pass_by" and k != "carry_on":
                    del options[k]
            if not options and self.breaker:
                self.handback("fight", "no move left that has not just failed", {"go": "look again, all moves are open"},
                              self.describe(s, foes))
                useless.clear()
                continue
            if not options:  # nothing left to try but what failed before
                raise Stop(f"no move left: {self.describe(s, foes)}")
            away = next((k for k in (("carry_on", "walk_away") if plods else ()) + ("go_home", "walk_away", "run_away")
                         if k in options), None)
            hits = [k for k in options if k.startswith("hit")]
            weakest = min(hits, default=None, key=lambda k: self.bars(near[int(k[4:]) - 1]["health"]))
            gassed = next((k for k in options if k.startswith("spray")), None)
            rule = ("break_free" if "break_free" in options and moves[-2:] != ["break_free"] * 2 and
                    (choked or s["wielding"] == "nothing") else
                    gassed if gassed and odds > .5 else
                    "shut_door" if "shut_door" in options else
                    self.best_shot(aims, foes, options) if any(k.startswith("shoot") for k in options) and (odds > .6 or self.AFAR.search(foes[0]["name"])) and best_aim >= 30 and stance != "leave" else
                    "draw_gun" if "draw_gun" in options and (odds > .8 or self.AFAR.search(foes[0]["name"])) and stance == "fight" else
                    "take_weapon" if near_by and "take_weapon" in options else
                    away if away and stance == "leave" else
                    "take_weapon" if "take_weapon" in options else
                    "indoors" if "indoors" in options and odds > 1 else
                    "narrow_place" if "narrow_place" in options and len(foes) > 1 and odds > .5 else
                    away if away and (futile or odds > 1 and stance != "fight" or swarm and moves[-3:] != [away] * 3 or (breath < 2 and not near)) else
                    "carry_on" if "carry_on" in options and foes[0]["dist"] > 8 and (odds <= 1 or self.shied_from(foes)) else
                    weakest or next(k for k in ("wait", "approach", away, *options) if k in options))
            text = (self.describe(s, foes) + (" A leg is broken: you lie on the ground and can only strike." if crawls else
                                              " You are held: a step away first has to break loose." if held else "") +
                    f"\nBy strength, health and breath together the enemies are {odds:.1f} times as strong as "
                    "the survivor. " + ("A blow takes much breath, and w" if self.heavy else "A blow takes little breath, but w") +
                    "ithout breath blows are slow and weak." +
                    (" You stand in a narrow place, only one of them can reach you at a time." if sides <= 1 else
                     f" They can stand on {sides} sides of you; several at once hold and crush.") +
                    (" In the dark only those within a few steps are seen; more of them are coming." if hidden > .3 else "") +
                    self.shied_from(foes) +
                    (self.worth_a_bullet(s, foes, odds, guns) if guns and any(re.match("shoot|draw", k) for k in options) else "") +
                    (" Your last ten moves have not lowered its health at all: go on like this and you lose." if futile else "") +
                    (f" An arm or leg is down to {self.worst_limb(s)} of 5; broken, it cannot hold or stand."
                     if self.worst_limb(s) <= 2 else "") +
                    (f"\nDecided for this encounter: {self.STANCES[stance]}." if stance else "") +
                    "\nLast moves: " + (", ".join(moves[-5:]) or "none") + "." +
                    "\nJust happened: " + (" ".join(self.messages[max(first, len(self.messages) - 4):]) or "nothing"))
            choice = self.decider.pick("move", text, "Which move is best for the survivor now? Kill what can be "
                                       "beaten without much harm, and get away before it turns bad.", options, rule)
            if asked_hp is None:
                asked_hp = self.worst_hp(s)
            if orders and orders[0] in every:
                choice = orders.pop(0)
            elif why := self.doubt(s, options, rule, odds, breath, moves, asked, asked_hp, futile, away, near):
                picked, times = self.handback("fight", why, {**every, "go": "look again: played by hand meanwhile"}, text, rule)
                asked, asked_hp = len(moves), self.worst_hp(self.state())
                if picked == "go":
                    useless.clear()
                    continue
                if picked in every:  # else there was nobody to ask
                    choice, orders = picked, [picked] * (times - 1)
            if choice.startswith("spray"):
                sprayed[near[int(choice[6:]) - 1]["name"]] = len(moves)
            moves.append(choice)
            if choice == "carry_on":
                if bags:
                    self.fetch(bags, bags_at, 5)
                return "alone"
            done = act[choice]()
            if held and choice in self.WALKS:  # broke loose or tried to, that took the turn, unless the clock stood still
                now = self.ask("state")
                done = any(now.get(k) != s.get(k) for k in ("time", "since_start", "pos"))
            with open(self.state_dir / "moves.log", "a") as f:  # to see afterwards what each move came to
                f.write(f"{s['time']} {s['pos'][:2]} {choice} {done} " + " ".join(
                    f"{c['name']}{c['dx']:+d}{c['dy']:+d}" for c in foes[:5]) + f" | {s['stamina']} | {self.refused}\n")
            self.refused = ""
            if done is False:
                useless.add(choice)
                unarmed |= choice == "take_weapon" and not held
            else:
                useless.clear()
            self.turns_fought += 1
        else:
            self.handback("fight", "this fight does not end", {"go": "leave this fight and carry on"})
            raise Stop("this fight does not end")
        if moves and last > 8 and moves[-1] in self.WALKS and set(moves) <= {"wait", *self.WALKS}:
            self.shied = [*self.shied, (nearest, last)]
        dead = [m for m in self.messages[first:] if re.search(r"\bdies\b|kill|destroy", m)]
        if any(re.search(self.SHUT_OUT, m, re.I) for m in dead):
            self.trips.pop("stalked", None)
        self.killed += len(dead)
        here = self.state()["pos"]
        names = {m[1] for d in dead for m in [re.search(r"[Tt]he ([a-z ]+?) (?:dies|is destroyed)", d)] if m}
        gone = [h for h in self.trips["hazards"] if h[4] in names and max(abs(h[i] - here[i] // 24) for i in (0, 1)) <= 2]
        if gone:  # it was still told as a danger weeks after its death
            self.trips["hazards"] = [h for h in self.trips["hazards"] if h not in gone]
            self.trips_file.write_text(json.dumps(self.trips))
        if moves:
            self.say("fight: " + "; ".join(dead[:6]) + " (" + ", ".join(
                f"{k} {moves.count(k)}x" for k in dict.fromkeys(moves)) + ")")
            if weapon and not re.search(self.BROKEN, self.state()["wielding"]) and \
                    self.plain(self.state()["wielding"]) != self.plain(weapon):
                self.recover(weapon)
                self.against = None
            self.treat()
            if dead and not self.hostiles(self.state(), 15):
                self.search_the_dead()
        if bags:
            self.fetch(bags, bags_at)

    STANCES = {"fight": "stand and fight them here, until they are dead or it turns bad",
               "leave": "no fight: get away from them, or put a door or distance between",
               "pass_by": "take no notice of them and go on with the errand, keeping an eye on them"}
    SHOOTS = "thorny|spitter|shocker|feral|turret|soldier"
    LEAVING = {"over_fence", "walk_away", "run_away", "go_home", "indoors", "shut_door"}
    shots = 0
    cornered = False
    facing = None  # the encounter that was last decided: who, how strong, and what to do about it

    def best_shot(self, aims, foes, options):
        """The surest aim there is time for before the first of them arrives."""
        time = 100 * (foes[0]["dist"] - 1) / max(.1, self.pace(foes[0]))
        ready = [m for m in aims if f"shoot_{m.lower()}" in options and (aims[m][0] <= time or len(aims) == 1)]
        ready = ready or [min((m for m in aims if f"shoot_{m.lower()}" in options), key=lambda m: aims[m][0])]
        return "shoot_" + max(ready, key=lambda m: (aims[m][1], -aims[m][0])).lower()

    def encounter(self, s, foes, options, odds):
        """What to do about those that came into view is for the decider, and when it is unsure for whoever watches, never for
        a rule; the moves after that only carry it out. Asked again when others turn up, or when it gets worse.
        As one question of three, for among six moves its voice for leaving was split over three of them.
        Gives back (the stance, whether it was decided just now)."""
        ways = [w for w, yes in (
            ("fight", any(re.match("hit|zap|shoot|draw|wait|approach|narrow", k) for k in options)),
            ("leave", self.LEAVING & set(options)), ("pass_by", "carry_on" in options)) if yes]
        names, hp, now, m = {c["name"] for c in foes[:8]}, self.worst_hp(s), self.hours(s), self.facing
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
        told = {}
        at_home = not self.away(s)
        if at_home and odds <= .5 and "fight" in ways and len(foes) <= 2:
            # he ran for days from a crawler in its cocoon in his own corridor, a tenth of his strength
            rule, told["fight"] = "fight", "; it is at his own house, much weaker than he is, and it will still be there tomorrow, " \
                "stronger if it is changing or pupating"
            told["leave"] = "; there is nowhere better to go than this house"
        if "pass_by" in ways:  # what each of them means for the way he is on
            told.setdefault("leave", "; the errand waits or is given up")
            if all(self.pace(c) <= .8 for c in foes):
                told["pass_by"] = "; all of them are slower than the survivor and fall behind"
            if any(re.search(self.SHOOTS, c["name"], re.I) for c in foes):
                told["pass_by"] = "; no way to be left alone: one of them hits from afar whoever it sees"
        quick = [c for c in foes if self.pace(c) > 1.05 and c["dist"] <= 25 and danger_of(c["name"]) >= .3]
        if quick and "leave" in ways:  # two raptors bit him in the back all the way home, while the crowd had long fallen behind
            who = " and ".join(sorted({c["name"] for c in quick}))
            slow = min((c["dist"] for c in foes if c not in quick), default=99)
            told["leave"] = told.get("leave", "") + f"; the {who} is faster than the survivor and bites from behind all the way"
            told["fight"] = f"; the {who} alone would be {self.odds(s, quick):.1f} times as strong as the survivor" + \
                (f", the others are {slow} m off" if slow < 99 else "")
        stance = self.judge(
            "encounter", self.describe(s, foes) + f"\nBy strength, health and breath together the enemies are {odds:.1f} times "
            "as strong as the survivor." + self.shied_from(foes) + (f" The errand: {self.aim}." if "pass_by" in ways else "") +
            (f" An arm or leg is down to {self.worst_limb(s)} of 5; broken, it cannot hold or stand." if self.worst_limb(s) <= 2 else "") +
            "\nJust happened: " + (" ".join(self.messages[-3:]) or "nothing"),
            "An encounter: what should the survivor do about these enemies? Fight what can be beaten without much harm, leave "
            "before what is too strong, and do not spend breath on what is no threat to the errand.",
            {w: self.STANCES[w] + told.get(w, "") for w in ways}, rule, grave=odds > 1.4 and rule == "leave")
        s, self.cornered = self.state(), False  # decided anew: what was decided before no longer counts
        self.facing = {"names": names | {c["name"] for c in self.hostiles(s)}, "odds": odds, "hp": self.worst_hp(s), "at": self.hours(s), "stance": stance}
        self.say(f"encounter: {', '.join(sorted(names))}, {foes[0]['dist']} m, {odds:.1f} times as strong as us: {stance} "
                 f"(model {self.decider.said} {self.decider.sure:.0%})")
        if odds > 1:
            self.beware(s, foes)
        return stance, True

    def beware(self, s, foes):
        """Where a gang stood that is too strong: the ways after this one lead around it. Also after a save is put back,
        for the gang stands there again."""
        foes = [c for c in foes if c["dist"] <= 30 and danger_of(c["name"]) >= .3]
        home = self.base_tile()
        if not foes:
            return
        first = max(foes, key=lambda c: danger_of(c["name"]))
        at = [(p + first[d]) // 24 for p, d in zip(s["pos"], ("dx", "dy"))]
        if home and max(abs(at[i] - home[i] // 24) for i in (0, 1)) < 2:  # no way leads around the own door
            return
        power, now = round(sum(danger_of(c["name"]) * self.bars(c["health"]) / 5 for c in foes), 1), round(self.hours(s), 2)
        same = [h for h in self.trips["hazards"] if h[:2] == at and h[4] == first["name"] and abs(now - h[3]) < 24]
        if same and same[0][2] >= power:
            return
        self.trips["hazards"] = [h for h in self.trips["hazards"] if h not in same] + [[*at, power, now, first["name"]]]
        self.trips_file.write_text(json.dumps(self.trips))
        self.mark()

    def worst_limb(self, s):
        return min((self.bars(v) for k, v in s["hp"].items() if k not in ("torso", "head")), default=5)

    def doubt(self, s, options, rule, odds, breath, moves, asked, asked_hp, futile, away, near):
        """Why this move should not be left to the rule or the small model, or None."""
        since = len(moves) - asked
        hp, d = self.worst_hp(s), self.decider
        if hp <= asked_hp - 1 and since > 1:
            return f"it goes badly: head or torso went from {asked_hp} to {hp} bars, the enemies are {odds:.1f} times as strong as you"
        # one against one in a doorway is the best place there is: asked when health goes, not because of the odds
        holds = self.held_pass and odds <= 2 and hp >= 3.5
        if holds:
            self.cornered = False
        if self.cornered and odds <= .6 and hp >= 3.5:  # one way left and an easy one: nothing to decide
            self.cornered = False
        if self.cornered and since > 2:
            self.cornered = False
            return f"to leave was decided, but no way to do that is open: it has come to a fight, and the enemies are {odds:.1f} times as strong as you"
        limb = self.worst_limb(s)
        if near and since > 1 and limb <= 1.5 and limb < self.asked_limb:
            self.asked_limb = limb
            return f"an arm or leg is about to break: {limb} of 5 bars, the enemies are {odds:.1f} times as strong as you"
        if since < 6:
            return None
        if futile and since >= 10:
            return "the last ten moves have not lowered its health at all"
        self.told = self.told if asked >= 0 else 0  # odds at the last hand-back: ask again only when they got worse
        if odds > max(1.3, 1.25 * self.told) and near and not away and not holds and \
                not {"shut_door", "indoors", "narrow_place"} & set(options):
            self.told = odds
            return f"they are {odds:.1f} times as strong and there is no way out"
        if d.said and d.said.split("_")[0] != rule.split("_")[0] and d.sure < d.UNSURE and \
                (odds > .8 and (near or odds > 1.3) or hp < 2.5):
            return f"unclear: the rule says {rule}, the model {d.said} but only {d.sure:.0%} sure, the enemies are {odds:.1f} times as strong as you"
        if len(moves) in (60, 120, 200, 300):
            return f"{len(moves)} moves and it goes on"
        return None

    def search_the_dead(self):
        """What the fallen carried: a weapon or armour among their clothes is worth the look."""
        look = self.do("look 5 corpse")
        cx, cy, _z = look["center"]
        fresh = {(cx + i["dx"], cy + i["dy"]) for i in look["items"]} - self.frisked
        for x, y in sorted(fresh, key=lambda a: max(abs(a[0] - cx), abs(a[1] - cy)))[:6]:
            if not self.do(f"goto @{x},{y} 1")["ok"] or self.hostiles(self.state(), 10):
                continue
            self.frisked.add((x, y))
            look = self.do("look 1 corpse")
            cx, cy, _z = look["center"]
            names = [n for i in look["items"] if (cx + i["dx"], cy + i["dy"]) == (x, y) for n in i.get("inside", [])]
            names = [self.short(n) for n in names if self.worth(n) >= 8]
            if names:
                r = self.do(f"take @{x},{y} " + ", ".join(names))
                self.say("on the dead: " + ", ".join(m.split("pick up: ")[1] for m in r.get("messages", []) if "pick up:" in m))

    @staticmethod
    def short(name):
        return re.split(r" [>(\[]", re.sub(r"^[^\w]+", "", name))[0].replace(",", " ")

    def fetch(self, bags, at, clear=12):
        """Take up the bags again that were put down for a fight; at home they may lie, before a trip one is put on."""
        if self.base_tile() and not self.away(self.ask("state")):
            return
        there = [c for c in self.hostiles(self.state(), 20) if self.pace(c) >= .3 and  # by the time we are there, so is it
                 max(abs(at[i] - self.state()["pos"][i] - c[d]) for i, d in ((0, "dx"), (1, "dy"))) <= clear]
        if there or self.hostiles(self.state(), clear) or not self.do(f"goto @{at[0]},{at[1]}")["ok"] or \
                self.hostiles(self.state(), 4):
            self.say(f"LEFT BEHIND at @{at[0]},{at[1]}: " + ", ".join(bags))
            return
        for bag in bags:
            self.activity(f"wear {bag}")

    def wait(self, foes):
        """One turn, or a few while nothing is close. At two steps a long weapon strikes first; with a short one the game
        only waits a turn. Its own choice of a target would take an animal that means no harm as well."""
        first, near = foes[0], [c for c in self.state().get("creatures", []) if c["dist"] <= 2 and not c.get("dz")]
        if near and min(c["dist"] for c in near) == 2 == first["dist"] and all(c["attitude"] == "hostile" for c in near):
            self.do("act autoattack")
            return
        for _ in range(1 if first["dist"] <= 4 else 3):
            self.do("act pause")

    STEPS = {(0, -1): "UP", (1, -1): "RIGHTUP", (1, 0): "RIGHT", (1, 1): "RIGHTDOWN", (0, 1): "DOWN",
             (-1, 1): "LEFTDOWN", (-1, 0): "LEFT", (-1, -1): "LEFTUP", (0, 0): "pause"}

    def strike(self, foe):
        before = len(self.messages)
        self.blow(foe)
        for m in self.messages[before:]:  # what this weapon does to them is learnt by using it
            if m.startswith("You ") and foe["name"] in m and \
                    not re.match(r"You (punch|kick|elbow|knee|headbutt|bite|slap|jab|claw)", m):  # fists prove nothing
                self.useless = self.useless + 1 if "no damage" in m else 0
                if self.against is True or re.search(self.BROKEN, self.last["wielding"] if self.last else ""):
                    continue
                self.shrugged[foe["name"]] = max(0, self.shrugged.get(foe["name"], 0) + (1 if "no damage" in m else -1))

    def blow(self, foe):
        r = self.ask("act " + self.STEPS[foe["dx"], foe["dy"]])
        if r.get("category") == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
            self.do("act YES")  # "will take a long time": out of breath, but it is next to us
        else:
            self.messages += [m for m in r.get("messages", []) if "safe mode" not in m]

    BREATHES = r"feral|maniac|murderer|scientist|survivalist|militia|bandit"  # the dead do not mind the gas

    def spray(self, foe):
        r = self.ask("use tear gas sprayer")
        if not r["ok"] or not any("Spray where" in line for w in r.get("windows", []) for line in w["lines"]):
            return False
        return self.do("act " + self.STEPS[foe["dx"], foe["dy"]])["ok"]

    ARMORED = r"amalgamation|soldier|armou?red|kevlar|skeletal juggernaut|riot|swat"

    def zap(self, foe):
        r = self.ask("use stun gun")
        if r.get("category") == "UILIST":  # which one of them
            r = self.ask("pick 1")
        if not r.get("ok") or "irection" not in json.dumps(r):
            self.ask("act QUIT")
            return False
        return self.do("act " + self.STEPS[foe["dx"], foe["dy"]])["ok"]

    PREY = r"^(\w+ chick$|chick$|chicken|rooster|duck|goose|turkey|pheasant|grouse|quail|pigeon|rabbit|hare|cottontail|squirrel|groundhog|woodchuck)"

    def clear_way(self, s):
        """An animal that means no harm stops every walk as long as it stands there. Small ones are food."""
        beside = [c for c in s.get("creatures", []) if c["dist"] <= 1 and not c.get("dz") and c["attitude"] != "hostile"
                  and (c["dx"], c["dy"]) in self.STEPS]
        for c in beside:
            if not re.search(self.PREY, c["name"], re.I):
                continue
            for _ in range(12):
                now = [d for d in self.state()["creatures"] if d["name"] == c["name"] and d["dist"] <= 1 and (d["dx"], d["dy"]) in self.STEPS]
                if not now:
                    break
                self.strike(now[0])
            r = self.ask(f"take corpse of a {c['name']}")
            self.say(f"killed a {c['name']}" + (", taken along" if r["ok"] else ""))
            return True
        if beside:
            self.do("act pause")  # it walks on by itself
        return bool(beside)

    TOO_MANY = 1.2  # times our strength; travelling on is not worth it then

    def unfit(self, s):
        """Why the survivor should not go on, or None."""
        broken = [k for k, v in s["hp"].items() if self.bars(v) == 0]
        return ("a portal storm outside" if "portal storm" in str(s.get("weather")).lower() and not s["outside"] else
                "broken " + ", ".join(broken) if broken else
                "badly hurt" if self.worst_hp(s) < 2.5 else
                "no weapon" if s["wielding"] == "nothing" and not self.arm() else
                "infected" if re.search(r"(?<!Dis)Infected|Septic", str(s["effects"])) else
                "bleeding" if self.bleeding(s) or "hypovol" in str(s["effects"]).lower() and
                not re.search("dehydr|parched", s["thirst"], re.I) else  # lost blood comes back with water alone
                # bruises hurt for days: who chose the trip saw the pain
                "in pain" if re.search("unmanag|severe|intense" if self.away(s) or self.chosen else self.TOO_SORE, s["pain"], re.I) else
                "bitten, with nothing to clean it" if self.festers and "Bite (" in str(s["effects"]) and self.away(s) else None)

    sore = ""  # the pain the survivor set out with

    def sore_abroad(self, s):
        """Hurt enough on the way out that the next fight starts badly: the way on is for another day."""
        return "pain has grown on the way out" if not self.desperate and self.away(s) and not re.search(self.TOO_SORE, self.sore, re.I) and \
            re.search(("" if "distract" in self.sore.lower() else "distract|") + self.TOO_SORE, s["pain"], re.I) else None

    holds = set()  # furniture that did not break
    larder = []  # the last such list of what there is to eat
    diet = {}  # what the eating menu last said was eaten, in kcal and in percent of the vitamins needed
    boiling = False

    festers = False  # a bite was found that could not be cleaned

    def away(self, s):
        """Whether the house is not right here."""
        home = self.base_tile()
        return bool(home) and max(abs(home[0] - s["pos"][0]), abs(home[1] - s["pos"][1])) > 20

    @staticmethod
    def bleeding(s):
        return [w for w in s.get("wounds", []) if w.get("bleeding")]

    def treat(self):
        """Stop the bleeding, then clean and bandage the other wounds, with what is at hand."""
        if self.treating:  # making bandages may lead to a fight, and that back to here
            return
        self.treating = True
        failed = set()
        cleaned = False
        try:
            for _ in range(20):
                s = self.state()
                todo = sorted((w for w in s["wounds"] if w["can_treat"] and w["part"] not in failed),
                              key=lambda w: (not w.get("bleeding"), w["part"] not in ("torso", "head")))
                if not cleaned and not (todo and todo[0].get("bleeding")):  # blood first, a bite can wait for that
                    cleaned = True
                    self.disinfect()
                    continue
                if todo and not todo[0].get("bleeding") and self.glasses(True) < 8 and s["thirst"].strip():
                    self.say("the clean water left is for drinking, not for scratches")  # a wound takes one to three glasses
                    return
                if not todo or self.hostiles(s, 6):
                    return
                part, bleeds = todo[0]["part"], bool(todo[0].get("bleeding"))
                r = self.ask(f"treat {part}")
                can = [re.sub(r"^>? *\d+: | \(x\d+\)$", "", e.strip()) for e in r.get("menu", {}).get("entries", [])
                       if "(disabled)" not in e]
                best = next((e for word in (("staunch", "emergency bandage", "pressure") if bleeds else ("bandage ", "")) for e in can
                             if word in e.lower()), None)
                if best:
                    if self.activity(f"pick {best}"):
                        self.say(f"treated {part}: {best}")
                    continue
                self.ask("act QUIT")
                if not bleeds and self.in_den(s) and self.stalked(s):  # what is missing stands outside of the door
                    failed.add(part)
                    continue
                unclean = re.search(r"Clean .*?(?:\(x(\d+)\))?  ?\(disabled\)", str(r.get("menu", {}).get("entries")))
                hour = self.hours(s)
                if unclean and not bleeds and (part, "soap") not in failed and not 0 <= hour - self.soapless < 6 and \
                        self.litres(6) >= 2.5 and re.search(r"\bbandage", str(self.ask("inv"))):  # two portions a wound
                    failed.add((part, "soap"))
                    try:
                        self.vessel()
                        for much in dict.fromkeys((2 * min(4, int(unclean[1] or 1)), 2, 1)):
                            try:
                                self.make(f"{much} soapy water")
                                break
                            except Died:
                                raise
                            except Stop:
                                if much == 1:
                                    raise
                        continue
                    except Died:
                        raise
                    except Stop as e:
                        self.say(f"no soapy water: {e}")
                        self.soapless = hour  # tried again when there may be water
                try:
                    if "bandages" in failed:
                        raise Stop("no more bandages to make")
                    self.make("makeshift bandage")
                except Died:
                    raise
                except Stop:
                    if bleeds and "cloth" not in failed:  # it does not stop by itself: what the house has is fetched
                        failed.add("cloth")
                        if self.cotton():
                            failed.discard("bandages")
                            continue
                    failed |= {"bandages", part}
                    if bleeds:
                        self.say(f"BLEEDING ({part}) and nothing to stop it with")
        finally:
            self.treating = False

    def disinfect(self):
        """A bite festers within hours, unless it is cleaned with the real thing."""
        for bite in re.findall(r"Bite \(([\w ]+)\)", str(self.state()["effects"])):
            for n in range(24):  # a wipe cleans it three times in ten, antiseptic nearly always
                for what in ("antiseptic", "alcohol wipe"):
                    r = self.ask("use " + what)
                    if r.get("category") == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":  # of the try before
                        self.ask("act YES")
                        r = self.ask("use " + what)
                    if parts := [e for e in r.get("menu", {}).get("entries", []) if bite in e]:
                        break
                    self.close()
                if not parts:
                    break
                # "a wound here can be treated, do that instead?": no, the bite first
                self.activity("pick " + re.search(r"\d+", parts[0])[0], other="no")
                self.close()  # the game shows its list again afterwards
                if f"Bite ({bite})" not in str(self.state()["effects"]):
                    self.say(f"disinfected the bite ({bite}) with {what}" + f", {n + 1}x" * bool(n))
                    break
            if f"Bite ({bite})" in str(self.state()["effects"]):
                self.festers = True
                self.say(f"BITTEN ({bite}) and no antiseptic at hand")
                if self.breaker and self.hours(self.state()) - self.trips.get("bitten", -99) > 12:
                    self.trips["bitten"] = self.hours(self.state())
                    self.handback("bitten", f"a bite in the {bite} and no antiseptic at hand", {"go": "carry on"},
                                  self.describe(self.state(), []))
                return

    def guarded(self, s, foe):
        """Where a turret or its searchlight stands, others do: no way leads past there again."""
        at = [(p + foe[d]) // 24 for p, d in zip(s["pos"], ("dx", "dy"))]
        if re.search("turret|searchlight", foe["name"]) and \
                not any(h[:2] == at and h[4] == foe["name"] for h in self.trips["hazards"]):
            self.trips["hazards"].append([*at, 40, round(self.hours(s), 2), foe["name"]])
            self.mark()

    def turn_back_from(self, s, foes):
        """Not on against such odds, and remember where that was."""
        if self.dark(s) and not s.get("lit_at_night"):  # those in far lamplight cannot see into the dark
            foes = [c for c in foes if c["dist"] <= 12]
        odds = self.odds(s, foes)
        if odds <= .6:
            self.weighed = 0
            return
        if odds <= 1.25 * self.weighed:  # thought over already, and it has not got worse
            return
        x, y, _z = s["pos"]
        near = min(foes, key=lambda c: c["dist"])
        at = [(x + near["dx"]) // 24, (y + near["dy"]) // 24]
        home = self.base_tile() or s["pos"]
        far = max(abs(home[i] - s["pos"][i]) for i in (0, 1))
        options = {"turn_back": f"give up this errand and walk the {far} tiles home; what is faster than us follows",
                   "walk_on": "keep to the way, and fight what comes close"}
        if at != [x // 24, y // 24]:
            options["go_around"] = "walk on, but in a wide circle around them"
        fast = [c["name"] for c in foes if self.pace(c) >= 1.25]
        choice = self.judge("way", f"{self.describe(s, foes)} Together they are {odds:.1f} times as strong as the survivor "
                            f"in the open (1 is an even fight). Faster than the survivor: {', '.join(fast) or 'none of them'}. "
                            f"{'It is dark, few see farther than 3 tiles.' if self.dark(s) else 'It is light, they see far.'} "
                            f"Food at home: {self.food_left()} portions.",
                            "Enemies near the way. What should the survivor do to come home alive and not with empty hands?",
                            options, "turn_back" if odds > self.TOO_MANY else "walk_on", grave=odds > 2 * self.TOO_MANY)
        self.weighed = odds
        if choice in ("walk_on", "go_around"):  # decided: not asked again as an encounter at the next step
            self.facing = {"names": {c["name"] for c in foes}, "odds": odds, "hp": self.worst_hp(s), "at": self.hours(s), "stance": "pass_by"}
        if choice == "walk_on":
            return
        self.trips["hazards"].append([*at, round(sum(danger_of(c["name"]) * self.bars(c["health"]) / 5 for c in foes), 1), round(self.hours(s), 2),
                                     near["name"]])
        if choice == "go_around":
            self.mark()
            return
        self.weighed = 0
        raise Stop(f"too many on the way: {self.describe(s, foes)}")

    aim = ""  # where the survivor is going, for whoever decides what to do about the enemies on the way
    held_up = 0

    def delayed(self, s, target, place=None):
        """The same way, and again something kept him from it: whether that is still worth it is not for the code to say."""
        if (place or target) != self.bound:  # the place itself: "from here" reads differently at every step
            self.bound, self.held_up, self.shied, self.held_at = place or target, 0, [], s["pos"]
        self.aim = target
        if len(self.shied) >= 3 and "(home)" not in target:  # not home, where each such step is on the way; the decider has said it three times: setting out once more only overrules it
            names = ", ".join(dict.fromkeys(name for name, _d in self.shied))
            foes = self.hostiles(s, 20)
            if self.chosen and self.handback(
                    "trip", f"turned back {len(self.shied)} times from {names} on the way {target}, a trip that was chosen",
                    {"go": "go on and pass them by at a distance", "home": "give it up, home"}, self.describe(s, foes), "home")[0] == "go":
                self.facing = {"names": {c["name"] for c in foes} | {name for name, _d in self.shied}, "odds": self.odds(s, foes) if foes else .5,
                               "hp": self.worst_hp(s), "at": self.hours(s), "stance": "pass_by"}
                self.shied = []
                return
            self.bound = None
            raise Stop(f"gave up the way {target}: turned back {len(self.shied)} times from {names}")
        if max(abs(a - b) for a, b in zip(s["pos"], self.held_at)) >= 12:  # he does get on, if in short stretches
            self.held_up, self.held_at = 0, s["pos"]
        self.held_up += 1
        if self.held_up % 8 == 0:
            picked, _times = self.handback("trip", f"held up for the {self.held_up}th time on the way {target}",
                                           {"go": "go on trying", "home": "give it up, home"}, self.describe(s, self.hostiles(s, 20)), "go")
            if picked == "home":
                raise Stop("given up, too much in the way")

    bound = None  # the place he is on the way to
    held_at = (0, 0, 0)  # where the count of being held up began
    passed = ()  # (name, metres) of those it was decided to walk on past
    shied = []  # (name, metres) of those he turned back from on this way, and that did not come after him
    weighed = 0  # the odds at which it was last decided to go on

    def walked_past(self, foes):
        """Are these only the ones it was just decided to take no notice of, none of them much nearer since?"""
        left = list(self.passed)
        for c in foes:
            known = [k for k in left if k[0] == c["name"] and c["dist"] > max(6, k[1] * 2 / 3)]
            if not known:
                return False
            left.remove(min(known, key=lambda k: abs(k[1] - c["dist"])))
        return True

    def go(self, target):
        # "DX DY" counts from where the walk begins, so an interrupted one does not start over from there
        if target.strip() == "home":  # and not some place on the map with "home" in its name
            self.home()
            return
        size, goal, stuck, far, sides = 24, None, 0, False, set()
        along = self.along(self.state())
        if re.fullmatch(r"-?\d+ -?\d+", target.strip()):
            goal = [p // size + int(d) for p, d in zip(self.state()["pos"], target.split())]
        for _ in range(150):
            s = self.state()
            foes = self.hostiles(s, 20)
            if foes and not self.walked_past(foes):
                if min(c["dist"] for c in foes) > 6:  # there is still time to leave
                    self.turn_back_from(s, self.hostiles(s))
                x, y = goal or (0, 0)
                self.delayed(s, f"to the map tile {x - s['pos'][0] // size} {y - s['pos'][1] // size} from here" if goal else
                             f"to {target}", goal and tuple(goal))
                self.passed = ()
                how = self.fight()
                self.soothe()
                s = self.state()
                if how == "alone":
                    self.passed = [(c["name"], c["dist"]) for c in self.hostiles(s)]
                if bad := self.unfit(s) or self.sore_abroad(s):
                    raise Stop(f"turning back, {bad}: {self.describe(s, [])}")
                self.rest(20, 4, False)  # the noise brings more of them, and they should find us with breath
                s = self.state()
            ahead = self.hostiles(s)
            self.turn_back_from(s, ahead)
            if self.meet(s):
                continue
            if goal:
                target = " ".join(str(g - p // size) for g, p in zip(goal, self.state()["pos"]))
                if target == "0 0":
                    self.regroup(along)
                    self.say("arrived")
                    return
            if target.startswith("@"):  # one tile, maybe rooms away: look again at each edge of sight
                before = self.state()["pos"]
                r = self.do("goto " + target)
                if (pos := self.state()["pos"])[:2] == [int(n) for n in target[1:].split(",")]:
                    self.say(f"arrived: {target}")
                    return
                if pos == before:
                    x, y = [int(n) // size - p // size for n, p in zip(target[1:].split(","), pos)]
                    if (x or y) and not far:  # from inside a house: leave the way the map knows
                        far = True
                        if self.do(f"travel {x} {y}")["ok"] and self.state()["pos"] != before:
                            continue
                    raise Stop(f"cannot get to {target}: {r.get('error') or r.get('stopped') or 'no step nearer'}")
                continue
            before = self.state()["pos"]
            leg = self.past_fences(goal) if goal else None
            r = self.travel(leg or target, s)
            now = self.state()
            if r["ok"] and stuck < 3 and (now["pos"] == before or "in the way" in " ".join(r.get("messages", []))) and \
                    not self.hostiles(now, 6):
                self.clear_way(now)
            stuck = stuck + 1 if self.state()["pos"] == before else 0
            if goal and stuck > 1 and "cannot reach" in " ".join(r.get("messages", [])) and self.fenced(leg or target):
                stuck = 0
                self.over_wire(now, goal, target)
                continue
            if stuck > 2:
                if goal and self.round_to(goal, sides):  # a fence or wall on this side: in from the next map tile
                    stuck = 0
                    continue
                why = f"no step nearer to {target}: {r.get('stopped') or r.get('error')}"
                if goal and self.blocked(why, now, goal):
                    stuck = 0
                    continue
                raise Stop(why)
            if not r["ok"]:
                if "you are there" in r["error"]:
                    return
                if goal and "'anyway'" in r["error"] and self.wire(now, goal) and self.blocked(r["error"], now, goal):
                    continue
                raise Stop(r["error"])
            if "stopped" not in r and leg in (None, target):
                self.regroup(along)
                self.say(f"arrived: {r.get('note', target)}")
                return
        raise Stop("too many interruptions on the way")

    def fenced(self, target):
        """Note that the next map tile toward @p target cannot be walked into from this one; False if that is known."""
        s = self.state()
        x, y = (p // 24 for p in s["pos"][:2])
        way = self.do("route " + target).get("route") or []
        if len(way) < 2:
            return False
        edge, now = sorted([[x, y], [x + way[1][0], y + way[1][1]]]), self.hours(s)
        known = self.trips.setdefault("fences", {"edges": [], "areas": {}})
        if any(e[:2] == edge and now - e[2] < 1 for e in known["edges"]):
            return False
        known["edges"] = [e for e in known["edges"] if e[:2] != edge and now - e[2] < 240] + [[*edge, round(now)]]
        places = self.do("overmap 15")["places"]
        name = next((n for n, dx, dy in places if [dx, dy] == way[1]), None)
        if name and sum(n == name for n, _dx, _dy in places) > 3:  # the fence goes all around it
            known["areas"][name] = round(now)
        self.trips_file.write_text(json.dumps(self.trips))
        self.say(f"fenced off from the map tile {way[1][0]} {way[1][1]}" + (f", {name}" if name else "") + ": looking for a way round")
        return True

    def past_fences(self, goal):
        """The next map tile, as "DX DY", of a way to @p goal around the fences met before; None if the game's own way is fine."""
        s, known = self.state(), self.trips.get("fences")
        if not known or s["pos"][2]:
            return None
        now, here = self.hours(s), tuple(p // 24 for p in s["pos"][:2])
        shut = {(tuple(a), tuple(b)) for a, b, when in known["edges"] if now - when < 240}
        seen = self.do("overmap 15")
        names = {(here[0] + dx, here[1] + dy): name for name, dx, dy in seen["places"]}
        fenced = {at for at, name in names.items() if now - known["areas"].get(name, -999) < 240}
        route = self.do(f"route {goal[0] - here[0]} {goal[1] - here[1]}").get("route") or []
        route = [(here[0] + dx, here[1] + dy) for dx, dy in route]
        if route and not any(tuple(sorted(leg)) in shut or (leg[0] in fenced) != (leg[1] in fenced)
                             for leg in zip(route, route[1:])):
            return None
        rows, power, bad = seen["overmap"], {}, {}
        for h in self.trips["hazards"]:
            power[h[0], h[1]] = power.get((h[0], h[1]), 0) + self.left(h, now)
        for (x, y), much in power.items():  # as far around as mark() does, which the game's own way keeps clear of too
            near = range(-2, 3) if much >= 12 else range(-1, 2)
            for i in near:
                for j in near:
                    bad[x + i, y + j] = bad.get((x + i, y + j), 0) + much
        wild = "field|forest|swamp|road|trail|pond|river|stream|lake|bank|cemetery"
        built = [at for at, name in names.items() if not re.search(wild, name)]

        def town(at):  # streets full of houses are full of zombies, seen before or not
            return sum(max(abs(at[0] - x), abs(at[1] - y)) < 3 for x, y in built) > 3
        far, queue = {here: 0}, [(0, here, [])]
        while queue:
            cost, at, way = heapq.heappop(queue)
            if at == tuple(goal):
                if cost > 3 * (abs(goal[0] - here[0]) + abs(goal[1] - here[1])) + 90:
                    return None
                return f"{way[0][0] - here[0]} {way[0][1] - here[1]}" if way else None
            if cost > far[at]:
                continue
            for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                to = at[0] + i, at[1] + j
                x, y = to[0] - here[0] + 15, to[1] - here[1] + 15
                if not (0 <= y < len(rows) and 0 <= x < len(rows[y])) or rows[y][x] == " " or tuple(sorted((at, to))) in shut:
                    continue
                more = cost + 1 + (30 if bad.get(to, 0) >= 5 else 0) + 6 * town(to) + \
                    15 * (to in fenced and to != tuple(goal))
                if more < far.get(to, 1e9):
                    far[to] = more
                    heapq.heappush(queue, (more, to, way + [to]))
        return None

    def car(self, tile):
        """Walk up to a vehicle and say what it lacks to drive."""
        for _ in range(12):
            foes = self.hostiles(self.state(), 20)
            if foes:
                self.fight()
            r = self.do(f"goto {tile} 1")
            v = self.do(f"car {tile}")
            if v["ok"]:
                break
            if not r["ok"]:
                raise Stop(f"cannot get to {tile}: {r['error']}")
        else:
            raise Stop(f"cannot get to {tile}")
        lacks = [what for what, bad in (("engine", not v["engines"]), ("wheels", not v["enough_wheels"]),
                                        ("controls", not v["controls"]), ("fuel", not v["fuel"])) if bad]
        self.say(f"{v['vehicle']} {tile}: " + (f"lacks {', '.join(lacks)}" if lacks else "MAY DRIVE") +
                 f"; engines {v['engines']}, fuel {v['fuel']}, {v['wheels']} wheels, {v['safe_speed']} mph, "
                 f"{'locked, ' if v['locked'] else ''}controls at {v['controls']}, broken: {', '.join(sorted(set(v['broken'])))}")
        return v

    TOO_SORE = "distress|unmanag|severe|intense"
    BAD_PAIN = "moderate|distract|distress|unmanage|intense|severe"

    def rest(self, minutes=60, stamina=4.5, pain=True):
        """Until breath (and pain) are fine again; fights what comes close meanwhile."""
        shut, end = False, None
        self.treat()
        self.soothe()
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
            if not shut or self.den_tile() and not self.in_den(self.state()):  # food and drink stand outside of it
                shut = True
                self.to_den()
            self.cool_off()
            self.ask("act wait")
            self.ask("pick Wait a while")  # asked only with a watch
            self.activity("pick 30 minutes")

    def activity(self, line, other="stop", until="DEFAULTMODE"):
        """Do something long, going on through its questions unless an enemy is close. It is done when @p until is shown.
        Any other question is left to the caller, or refused with other="no"."""
        self.in_need = self.too_full = False
        self.missing = ""
        r, no_vessel = self.ask(line), False
        for _ in range(60):
            self.messages += r.get("messages", [])
            where = r.get("category", "DEFAULTMODE")
            if where in ("DEFAULTMODE", until):
                self.missing = " ".join((r.get("cannot_make") or {}).values())
                return r["ok"]
            if where == "UILIST":
                asked = str(r.get("menu", ""))
                # out of breath, half built already, or a step of a craft
                for choice in ("Continue after a break", "Resume", "Wait for it to finish",
                               "Put it down and start working", "Pour into a container",
                               "Read once", "makeshift bandage", "liquid soap", "soap bar",  # which one to use up
                               "Pour on the ground"):
                    if choice == "Pour into a container" and no_vessel:
                        continue
                    r = self.ask(f"pick {choice}")
                    if r["ok"]:
                        break
                else:
                    if "Use which" in asked:
                        r = self.ask("pick 0")
                        continue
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
                if "before going on" in self.question(r):
                    self.ask("act YES")
                    self.in_need = True
                    return False
                if self.storm_at_work():
                    self.ask("act YES")
                    return False
                # never IGNORE: it silences this kind of warning, attacks too, until the activity ends
                r = self.ask("act NO")
            elif where == "POPUP_WAIT":  # why it cannot go on
                text = " ".join((r.get("windows") or [{}])[-1].get("lines", []))
                r = self.ask("act ANY_INPUT")
                no_vessel |= "suitable container" in text
                if "don't have the required" in text:
                    raise Stop(re.sub(r"\s+", " ", text).strip())
            elif where == "YESNO" and re.search("Stop (waiting|resting)", self.question(r)):  # tired: go to bed
                self.ask("act YES")
                return False
            elif where == "YESNO" and "Stop practicing" in self.question(r):  # the next level is another lesson, with a fresh mind
                r = self.ask("act YES")
            elif where == "YESNO" and "Keep practicing" in self.question(r):  # one lesson at a time, or hours go by with a tired mind
                r = self.ask("act NO")
            elif where == "YESNO" and "continue crafting" in self.question(r):  # at hand, or it would not ask
                r = self.ask("act YES")
            elif where == "YESNO" and "Really step into" in self.question(r):
                r = self.step_into(r)
            elif where == "INVENTORY" and re.search(r"Pour .* into", str(lines := self.ask("screen").get("text"))):
                r = self.pour(lines)
            elif other == "no" and where == "INVENTORY":  # eaten, and back in the menu
                self.close()
                return True
            elif other == "no":
                self.too_full = "full already" in self.question(r)
                if not self.ask("act NO")["ok"]:
                    self.ask("act QUIT")
                return False
            else:
                self.check_alive()
                raise Stop(f"the game asks something ({where}), see `state`")
        return False

    sheltering = False

    def storm_at_work(self):
        """Whether to drop the work under the open sky because a portal storm came up; asked once for each storm."""
        if self.sheltering or not self.fire_side:
            return self.sheltering and bool(self.fire_side)
        s = self.ask("state")
        now = self.hours(s)
        if not s.get("outside") or "portal storm" not in str(s.get("weather")).lower() or 0 <= now - self.trips.get("storm_asked", -99) < 1:
            return False
        self.trips["storm_asked"] = now
        self.sheltering = self.judge(
            "storm", f"{s['time']}, {s['weather']}. {self.describe(s, self.hostiles(s, 60))} The survivor works at a fire outside the door of the home. A portal storm "
            "passes in an hour or less. While it lasts things out of other worlds appear around whoever is in the open; some daze, some kill. "
            "Nothing appears beside somebody under a roof, least of all in a cellar. Work left half done keeps, and can be finished later.",
            "Go on working out there, or leave everything and go in?",
            {"in": "leave it all and go inside until it is over", "stay": "go on working"}, "in") == "in"
        return self.sheltering

    def undisturbed(self, line, times=8, again=None):
        """An activity that is taken up again after each fight, with another command if given."""
        for _ in range(times):
            if self.activity(line):
                return True
            if self.sheltering:
                return False
            line = again or line
            if self.in_need:
                self.needs()
            if self.hostiles(self.state(), 8):
                self.fight(8)
        return False

    def build(self, tile, name):
        """Walk up to the tile @x,y and build there until it is done."""
        for _ in range(20):  # a cough is enough to interrupt it
            first, at = len(self.messages), self.do(f"goto {tile} 1").get("pos")
            if not self.undisturbed(f"build {tile} {name}", 1):
                if self.state()["pos"] == at:  # no meal and no fight led away from it
                    break
                continue
            if any("finished construction" in m for m in self.messages[first:]):
                self.say(f"built {name} at {tile}")
                return
            if self.missing and not self.fetch_parts(tile):
                break
        self.say(f"not built: {self.missing or 'interrupted, see `state`'}")

    def fetch_parts(self, tile):
        """Drag one missing part of a construction next to it, from the nearest place where it was seen."""
        short = re.search(r"components are missing: (.*)", self.missing)
        if not short:
            return False
        self.note_items(self.do("look 20"))
        x, y = (int(n) for n in tile.lstrip("@").split(","))
        z = self.state()["pos"][2]
        for part in short[1].split(" and "):
            for one in part.split(" or "):  # "4 planks" is listed as "4 x plank"
                want = re.sub(r"^\d+ ", "", one.strip())
                want = want[:-1] if want.endswith("s") else want
                heaps = []
                for key, names in self.seen.items():
                    ix, iy, iz = (int(n) for n in key.split(","))
                    away = max(abs(ix - x), abs(iy - y))
                    if iz == z and 5 < away < 40 and any(re.fullmatch(rf"(\d+ x )?{re.escape(want)}s?", n)
                                                         for n in names):
                        heaps.append((away, ix, iy))
                for _away, ix, iy in sorted(heaps):
                    self.seen[f"{ix},{iy},{z}"] = []  # what is left there shows in the next look
                    beside = self.do(f"goto {tile} 1")["pos"]
                    try:
                        self.haul(f"@{ix},{iy}", f"@{beside[0]},{beside[1]}", want)
                        return True
                    except Died:
                        raise
                    except Stop as e:  # used up since it was seen there
                        self.say(f"no {want} at @{ix},{iy} any more: {e}")
        return False

    def push(self, start, end, *full):
        """Drag the furniture on @x,y to another tile, by a way found on the map: to block a gap, or clear one."""
        spot, goal = (tuple(int(n) for n in t.lstrip("@").split(",")) for t in (start, end))
        self.do(f"goto {start} 1")
        s = self.state()
        (px, py, _z), (rx, ry) = s["pos"], s["map_radius"]

        # the map shows ourselves where we stand, not the stool below us
        under = any(not f["dx"] and not f["dy"] for f in self.do("look 1")["features"])

        def free(x, y, on=".`',"):
            if (x, y) in full:
                return False
            x, y = x - px, y - py
            if not x and not y:
                return "@" in on or not under
            if (x + px, y + py) == spot:
                return True
            return abs(x) <= rx and abs(y) <= ry and s["map"][y + ry][x + rx] in on

        litter = {(px + i["dx"], py + i["dy"]) for i in self.do("look 20")["items"]
                  if not any("corpse" in n for n in i["names"])}
        litter |= {(px + x, py + y) for x in range(-rx, rx + 1) for y in range(-ry, ry + 1)
                   if s["map"][y + ry][x + rx] == "!"}  # round a corner, only the map remembers them
        litter -= {(px + f["dx"], py + f["dy"]) for f in self.do("look 20")["features"] if not re.search(r"\bdoor", f["name"])}

        litter -= set(full)

        def beside(f, us):
            return f != us and max(abs(f[0] - us[0]), abs(f[1] - us[1])) <= 1

        reach = {(px + x, py + y) for x, y in self.spread(s, [(0, 0)])
                 if s["map"][y + ry][x + rx] != "^"}  # slime, fire: goto keeps off those

        def places(f):  # to hold it from
            return [us for us in ((f[0] + x, f[1] + y) for x, y in self.STEPS)
                    if us in reach and us != spot]
        ways, count = {}, itertools.count()
        todo = [(0, next(count), spot, us, None) for us in places(spot)]
        while True:  # the shortest way over (where it stands, where we stand)
            if not todo:
                raise Stop(f"no way to drag it from {start} to {end}")
            cost, _n, f, us, before = heapq.heappop(todo)
            if (f, us) in ways:
                continue
            ways[f, us] = before
            if f == goal:
                break
            for d in ((0, -1), (1, 0), (0, 1), (-1, 0)):
                to = f[0] + d[0], f[1] + d[1]
                if to not in (goal, spot) and not free(*to) and to not in litter:
                    continue
                # it is pushed or pulled along with us, or shoved sideways while we stand still
                along = d in ((f[0] - us[0], f[1] - us[1]), (us[0] - f[0], us[1] - f[1]))
                then = (us[0] + d[0], us[1] + d[1]) if along else us
                if beside(to, then) and (then == f or then in reach):
                    heapq.heappush(todo, (cost + 1 + 8 * (to in litter), next(count), to, then, (f, us)))
            for side in places(f):
                heapq.heappush(todo, (cost + 4, next(count), f, side, (f, us)))
        path = [(f, us)]
        while ways[path[-1]]:
            path.append(ways[path[-1]])
        path.reverse()
        holding = False

        def standing(at):
            look = self.do("look 3")
            return any((look["center"][0] + n["dx"], look["center"][1] + n["dy"]) == at and n["name"] == what
                       for n in look["features"])

        look = self.do("look 20")
        what = next((n["name"] for n in look["features"]
                     if (look["center"][0] + n["dx"], look["center"][1] + n["dy"]) == spot), None)
        if not what:
            raise Stop(f"no furniture in sight at {start}")
        for tile in dict.fromkeys(f for f, _us in path if f in litter):  # it does not go over loose things
            self.do(f"goto @{tile[0]},{tile[1]} 1")
            for _ in range(20):
                if not self.activity(f"take @{tile[0]},{tile[1]} all"):
                    break
            at = self.state()["pos"]
            if any((at[0] + i["dx"], at[1] + i["dy"]) == tile for i in self.do("look 2")["items"]):  # no room in the bags
                way = {f for f, _us in path}
                aside = min((t for t in reach - way - litter), default=None,
                            key=lambda t: abs(t[0] - tile[0]) + abs(t[1] - tile[1]))
                if aside:
                    self.clear_tile(*tile, aside)
        for (f, us), after in zip(path, path[1:] + [None]):
            if after and after[0] != f:
                if not holding:
                    self.do(f"goto @{us[0]},{us[1]}")
                    self.ask("act grab")
                    self.do(f"act {self.STEPS[f[0] - us[0], f[1] - us[1]]}")
                    holding = True
                first = len(self.messages)
                for _ in range(10):  # heavy things take a few tries
                    if standing(after[0]):
                        break
                    if self.hostiles(self.state(), 5):
                        self.ask("act grab")
                        self.fight(8)
                        return self.push(f"@{f[0]},{f[1]}", end)
                    self.activity(f"act {self.STEPS[after[0][0] - f[0], after[0][1] - f[1]]}")
                    if re.search("collides|in the way", " ".join(self.messages[-1:])):
                        self.ask("act grab")  # something we did not see from afar: another way then
                        if after[0] == goal or len(full) > 12:
                            raise Stop(f"it stands at @{f[0]},{f[1]} now, and @{after[0][0]},{after[0][1]} is not free")
                        return self.push(f"@{f[0]},{f[1]}", end, *full, after[0])
                else:
                    self.ask("act grab")
                    raise Stop(f"it stands at @{f[0]},{f[1]} now, on the way to @{after[0][0]},{after[0][1]}: "
                               + " ".join(dict.fromkeys(self.messages[first:])))
            elif holding:
                self.ask("act grab")
                holding = False
        self.say(f"dragged it to {end}")

    def read(self, book):
        """Read a book until there is nothing left to learn from it, or the light or the day is gone."""
        for _ in range(12):
            first = len(self.messages)
            if self.hostiles(self.state(), 8):
                self.fight(8)
            done = self.activity(f"read {book}", other="no")
            news = [m for m in self.messages[first:] if re.search("learn|skill|can't|cannot|dark|too |no longer|finish|needed to", m, re.I)]
            self.say(f"{self.state()['time']}: {' '.join(news[-3:]) or 'read on'}")
            if self.in_need:  # food, water or sleep first
                self.needs()
                if "Dead" in self.state()["tiredness"]:
                    break
                continue
            if not done or re.search("can't|cannot|dark|no longer|already|needed to", " ".join(news), re.I):
                break

    HEAVY = r"sledge ?hammer|Halligan bar|fire axe|wood axe|crowbar|baseball bat|sturdy stick|(?<!in progress )(?:large )?wooden club"

    def smash(self, tile):
        """Break what stands on @x,y to pieces with the heaviest thing he carries: planks, nails and firewood."""
        before = self.plain(self.state()["wielding"])
        mine = "; ".join(w for w in self.ask("gear").get("weapons", []) if "(carried)" in w or "(wielded)" in w)
        heavy = re.search(self.HEAVY, mine) or self.fetch_heavy()
        if not heavy or re.search(self.HEAVY, before):
            return self.smash_on(tile)
        self.wield(heavy[0])
        try:
            return self.smash_on(tile)
        finally:
            if before != "nothing":
                self.recover(before)

    def fetch_heavy(self):
        """Go to where something heavy lies in the house: it is too long for a bag, so it is taken in hand there."""
        px, py, pz = self.state()["pos"]
        near = []
        for at, names in self.seen.items():
            x, y, z = (int(n) for n in at.split(","))
            found = re.search(self.HEAVY, "; ".join(names))
            if found and z == pz and max(abs(x - px), abs(y - py)) <= 15:
                near.append((max(abs(x - px), abs(y - py)), f"@{x},{y}", found))
        for _far, at, found in sorted(near, key=lambda n: n[:2]):
            self.undisturbed(f"goto {at} 1")
            lies = self.do(f"look 1 {found[0]}")
            if lies["items"]:
                return found
            self.note_items(self.do("look 2"))  # somebody took it
        return None

    def smash_on(self, tile):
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
            if self.bars(self.state()["stamina"]) < 2:  # without breath nothing breaks, and the heat only grows
                self.rest(30, 4)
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

        with self.lamp_at_home():  # nobody sews in the dark
            if begun():
                go_on()
            else:
                r = self.ask(f"make {what}")
                if "rotten components" in str(r):
                    self.ask("act NO")
                    self.close()
                    raise Stop(f"only rotten things left for {what}")
                if not r["ok"]:
                    raise Stop(f"cannot make {what}: {r.get('error', '')}")
                self.undisturbed("state", again=f"use {half}")
            for _ in range(4):  # an interruption looks like the end of it
                if not begun():
                    break
                go_on()
        done = not begun()
        self.say(f"{'made' if done else 'not finished:'} {what}")
        return done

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
                self.say(f"not tired: {s['tiredness'] or 'wide awake'}, {s['time']}")
                return
            if self.dusk() and 16.4 <= self.clock(s) <= 20 and not re.search("dead|exhaust", s["tiredness"], re.I):
                return  # the trip first
            self.needs()
            self.to_den()
            left = 17.5 - self.clock(s)  # a trip at dusk is slept away by whoever went to bed in the forenoon
            alarm = min(9, int(left)) if self.dusk() and 3 <= left <= 13 else 0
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
                elif where == "POPUP_WAIT":
                    r = self.dismiss()
                elif alarm and "Set alarm to" in str(r.get("menu", "")) and \
                        (woken := self.ask(f"pick Set alarm to wake up in {alarm} hours"))["ok"]:
                    r = woken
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
        """Thin out what roams near the house: go and be seen, then meet them one by one in the doorway.
        @p target counts in steps from the store. True if nobody is left there."""
        for _ in range(times):
            self.needs()
            self.stash()
            self.rest(60, 4.5, False)
            if bad := self.unfit(self.state()):
                raise Stop(f"no hunting, {bad}")
            x, y, _z = self.base_tile() or self.state()["pos"]
            dx, dy = (int(n) for n in target.split())
            foes, stuck = [], 0
            for i in range(1, 9):
                s = self.state()
                if foes := self.hostiles(s, 32):
                    break
                self.do(f"goto @{x + dx * i // 8},{y + dy * i // 8} 1 40")
                stuck = stuck + 1 if self.state()["pos"] == s["pos"] else 0
                if stuck == 3:
                    break
            foes = foes or self.hostiles(self.state(), 32)
            if not foes:
                x, y, _z = self.state()["pos"]
                self.quiet(x // 24, y // 24)
                self.say(f"nobody there, map tile {x // 24},{y // 24}")
                return True
            self.say(f"seen: {self.describe(self.state(), foes)}")
            self.doorway()
        return False

    def doorway(self):
        """Call them, go back to the doorway and fight what follows there."""
        x, y, _z = self.state()["pos"]
        before = self.killed
        post = self.base_tile() if not self.post_file.exists() else json.loads(self.post_file.read_text())

        def too_quick():
            return any(re.search(self.SHUT_OUT, c["name"]) for c in self.hostiles(self.state(), 45))
        if too_quick():
            return self.shut_out(post)
        self.yell()
        for _step in range(20):
            s = self.state()
            if s["pos"] == post:
                break
            if self.hostiles(s, 1) or self.pressed(self.hostiles(s)):
                self.fight(8)
            elif not self.steps_to(s, post, 15):
                break
        for waited in range(24):
            if too_quick() and not self.hostiles(self.state(), 3):
                self.shut_out(post)
                break
            if self.hostiles(self.state(), 12):
                self.fight(12)
                continue
            if waited in (0, 8):
                self.yell()
            elif waited > 12 and not self.hostiles(self.state(), 45):
                break
            self.do("act pause 5")
        self.tame(x // 24, y // 24, 1.5 * (self.killed - before))
        s = self.state()
        self.say(f"killed {self.killed - before}; after it: {self.describe(s, self.hostiles(s))}")

    def siege(self):
        """By day: call them to the open door of the house, and fight them one at a time from inside it."""
        if not self.post_file.exists():
            return False
        x, y, _z = json.loads(self.post_file.read_text())
        self.say("calling them to the door")
        before = self.killed
        self.do(f"goto @{x},{y}")
        for door in self.trips.get("doors", []):
            if abs(door[0] - x) + abs(door[1] - y) == 1:
                self.do(f"goto @{door[0]},{door[1]}")  # walking into it opens it
        self.doorway()
        self.treat()
        self.pulp(12)
        self.to_den()
        return self.killed > before

    def quiet(self, x, y):
        """Seen with own eyes: nobody is left around that map tile."""
        for h in self.trips["hazards"]:
            if max(abs(h[0] - x), abs(h[1] - y)) <= 1 and not re.search("turret|searchlight", h[4]):
                h[2] = round(h[2] / 4, 1)
        self.trips.setdefault("cleared", []).append([x, y, round(self.hours(self.state()))])
        self.trips_file.write_text(json.dumps(self.trips))

    def one_horde(self):
        """Restored saves repeat a death: what killed at about the same time and place is one crowd, not three."""
        kept = []
        for h in sorted(self.trips["hazards"], key=lambda h: -h[2]):
            if h[4] != "died here" or not any(k[4] == h[4] and abs(k[3] - h[3]) <= 24 and
                                              max(abs(k[0] - h[0]), abs(k[1] - h[1])) <= 2 for k in kept):
                kept.append(h)
        self.trips["hazards"] = kept

    def tame(self, x, y, power):
        """Fewer of them roam around that map tile now."""
        for h in sorted(self.trips["hazards"], key=lambda h: max(abs(h[0] - x), abs(h[1] - y))):
            if max(abs(h[0] - x), abs(h[1] - y)) <= 2 and power > 0:
                h[2], power = round(max(0, h[2] - power), 1), power - h[2]
        self.trips["hazards"] = [h for h in self.trips["hazards"] if h[2] > 0]

    def campaign(self, hours):
        """Days on its own: sleep, heal, go to quiet places, and thin out what guards the others."""
        if not self.base_file.exists():  # nearly every errand starts and ends there
            raise Stop("no base yet: stand in the house to live in, beside what holds a fire, and call `auto base`; then `auto den`"
                       " in a room with a door and no window, and `auto door @X,Y` for each door to the outside")
        self.one_horde()
        end = self.hours(self.state()) + hours
        self.better = [self.hours(self.state()), self.food_left()]
        while self.hours(self.state()) < end:
            try:
                if self.campaign_step() is False:
                    return
            except Died:
                raise
            except (Stop, LookupError, TypeError, ValueError, AttributeError) as why:  # a gap in the rules, or a mistake in them
                if not self.breaker:
                    raise
                if self.ask("state").get("category", "DEFAULTMODE") in ("UILIST", "INVENTORY", "DIRECTION"):
                    self.close()  # the next step would answer what was left open: that burned the house down once
                way = [f"{f.name}:{f.lineno}" for f in traceback.extract_tb(why.__traceback__)[2:]]
                self.say("came from " + " > ".join(way[-5:]))
                where = "" if isinstance(why, Stop) else " at line " + way[-1].split(":")[1] if way else ""
                self.handback("stuck", f"{type(why).__name__}{where}: {why}", {"go": "carry on with the day"},
                              self.describe(self.state(), []))

    def no_progress(self, s, clock):
        """Asks when a day went by in want of food, or when he only gets worse."""
        now, food = self.hours(s), self.food_left()
        if food > self.better[1] or food >= 20:
            self.better = [now, food]
        ill = re.search(r"(?<!Dis)Infected|Septic", str(s["effects"]))
        if now - self.better[0] < 24 and not (ill and now - self.better[0] > 6):
            return
        self.better = [now, food]
        self.handback("no progress", ("infected" if ill else "a day without more food at home") + f", {food} portions left",
                      {"go": "carry on"}, f"{clock}. {self.describe(s, [])} {s['effects']}")

    # what goes wrong over days, each with the words for it from bad to worse
    AILING = [("weight", r"(underweight)|(emaciated)|(skeletal)"),
              ("blood loss", r"(mild hypovol)|(moderate hypovol)|(advanced hypovol)|(severe hypovol)"),
              ("anemia", r"(early anemia)|((?<!early )(?<!severe )anemia)|(severe anemia)"),
              ("iron", r"(early iron def)|((?<!early )(?<!acute )iron def)|(acute iron def)"),
              ("scurvy", r"(early scurvy)|((?<!early )(?<!bad )scurvy)|(bad scurvy)"),
              ("calcium", r"(early hypocalc)|((?<!early )hypocalc)"),
              ("infection", r"(bite \()|((?<!dis)infected)|(septic)")]

    def ailments(self, s):
        """Signs of what ruins the health over days: {what: [how bad, in words]}."""
        said = f"{s.get('weight_feeling', '')}; {'; '.join(map(str, s['effects']))}"
        bad = {}
        for what, pattern in self.AILING:
            for m in re.finditer(pattern, said, re.I):
                bad[what] = max(bad.get(what, [0, ""]), [m.lastindex, m[0].strip(" (").lower()])
        now, date = self.hours(s), s["date"]
        if not self.away(s) and not self.hostiles(s, 15):
            self.pantry()
            self.close()
        if "yesterday" in self.diet:
            days = self.trips.setdefault("kcal", {})
            today = datetime.strptime(date.split(", ")[-1][:3] + " " + date.split()[-1] + " 2000", "%b %d %Y").toordinal()
            days[str(today - 1)] = self.diet["yesterday"]
            last = [days[k] for k in sorted(days, key=int) if today - 3 <= int(k) < today]
            if len(last) > 1 and sum(last[-2:]) < 2400:
                bad["food"] = [1 + (sum(last[-2:]) < 1200), f"only {' and '.join(map(str, last[-2:]))} kcal eaten on the last two days"]
            elif last and last[-1] < 1000:
                bad["food"] = [1, f"only {last[-1]} kcal eaten yesterday"]
            for k in ("iron", "calcium", "vitamin c"):
                if self.diet.get(k, 100) >= 65:
                    self.trips.setdefault("fed", {})[k] = now
                # the menu counts from midnight: before the day's pill it says nothing yet
                elif now - self.trips.setdefault("fed", {}).setdefault(k, now) > 48:
                    bad.setdefault(k, [1 + (self.diet[k] < 30), f"{k} intake {self.diet[k]}% of the need"])
        wounds = self.trips.setdefault("wounds", {})
        open_now = {f"{w['part']} {w['name']}" for w in s["wounds"] if not re.search("bruis|scratch", w["name"])}
        for w in set(wounds) - open_now:
            del wounds[w]
        for w in open_now:
            if now - wounds.setdefault(w, now) > 48:
                bad["wound"] = [1 + (now - min(wounds.values()) > 120), f"{w} open for {(now - wounds[w]) / 24:.0f} days"]
        for k, v in s["hp"].items():
            if self.bars(v) <= 1.5:
                bad[k] = [1 + (self.bars(v) == 0), f"{k} at {self.bars(v)} of 5"]
        return bad

    def health_watch(self, s, clock):
        """Long-term health is no matter for the autopilot: what is new or worse goes up at once, the rest once a day."""
        now, old = self.hours(s), self.trips.get("ailing", {"at": -99, "seen": {}})
        if not self.breaker or now - self.trips.get("examined", -99) < 2 or self.hostiles(s, 15):
            return
        self.trips["examined"] = now
        bad = self.ailments(s)
        worse = [k for k, v in bad.items() if v[0] > old["seen"].get(k, 0)]
        if not bad or not worse and now - old["at"] < 24:
            self.trips["ailing"] = {**old, "seen": {k: min(v, bad[k][0]) for k, v in old["seen"].items() if k in bad}}
            return
        self.trips["ailing"] = {"at": now, "seen": {k: v[0] for k, v in bad.items()}}
        home, d = not self.away(s), self.diet
        stock = ", ".join(f"{name} {kcal} kcal" for name, kcal, *_ in sorted(self.larder, key=lambda a: -a[1])[:8]) if home else ""
        raw = ", ".join(f"{n} {re.sub(r'[(].*?[)]', '', what)}" for n, what, *_ in self.to_cook()) if home else ""
        options = {"eat": "eat at home until full", "cook": "cook what is raw and boil water, then eat until full",
                   "treat": "see to the wounds", "rest": "stay in for two hours, xN for longer"}
        spots = [(f"fetch_{i + 1}", a) for i, a in enumerate(self.food_spots()[:4])] + \
                [(f"forage_{i + 1}", a) for i, a in enumerate(self.wild_places()[:3])] + \
                [(f"eggs_{i + 1}", a) for i, a in enumerate(self.egg_rounds())]
        options |= {k: a[0] for k, a in spots}
        if self.water_known():
            options["water"] = "fetch water, and boil it"
        options["go"] = "carry on with the day as it is"
        choice, times = self.handback(
            "health", "; ".join(f"{k}: {v[1]}" + (" (new or worse)" if k in worse else "") for k, v in bad.items()), options,
            f"{clock}. {self.describe(s, [])} All parts: " + ", ".join(f"{k} {self.bars(v)}" for k, v in s["hp"].items()) +
            f". {s['hunger']}, {s['thirst']}, {s['tiredness']}. Eaten: {d}. At home {self.larder_told()}, "
            f"{self.glasses(True)} glasses of clean and {self.glasses(False)} of raw water. Ready to eat: {stock or 'nothing'}. "
            f"To cook: {raw or 'nothing'}.", "go")
        if choice == "rest":
            self.to_den()
            self.pass_time(120 * times)
        elif choice == "water":
            self.water(True)
            self.kitchen()
        elif choice == "treat":
            self.home()
            self.at_base()
            self.treat()
        elif choice in ("eat", "cook"):
            self.home()
            self.at_base()
            if choice == "cook":
                self.cook(told=True)
            self.eat_up()
        elif choice in dict(spots):
            dict(spots)[choice][1]()

    def eat_up(self):
        """Eat and drink what is at hand until the stomach is full."""
        self.at_base()
        had = []
        for _ in range(12):
            s = self.state()
            drink = bool(re.search("thirst|dehydr|parched", s["thirst"], re.I))
            if self.hostiles(s, 15) or re.search("full|engorged", s["hunger"], re.I):
                break
            if not (got := self.consume(drink) or drink and self.consume(False)):
                break
            had.append(got)
        self.say("ate up: " + (", ".join(had) or "nothing at hand"))

    def outfit(self):
        """What a bare house and the grass around it still give, once a day: an edge from a flaking rock, with it
        bandages and a bag from a flag, and a stake from a plank. Two weeks were played with a bent pipe over all that."""
        s = self.state()
        if self.trips.get("outfit") == s["date"] or self.dark(s) or self.unfit(s) or self.worst_hp(s) < 3 or not self.base_tile():
            return
        self.trips["outfit"] = s["date"]
        x, y, _z = self.base_tile()
        self.to_floor([x, y, 0])
        look = self.do("look 30")
        if self.hostiles(self.state(), 30):
            return self.to_den()
        cx, cy, _z = look["center"]

        def near(kind, pattern):
            tiles = []
            for i in look[kind]:
                names = i.get("names") or [i.get("name", "")]
                if any(re.search(pattern, n.split(" > ")[0]) for n in names):
                    tiles.append((max(abs(i["dx"]), abs(i["dy"])), f"@{cx + i['dx']},{cy + i['dy']}"))
            return [at for _far, at in sorted(tiles)]

        def get(what):
            for at in near("items", what):
                if self.do(f"goto {at} 1").get("ok") and self.ask(f"take {at} {what}").get("ok"):
                    return True
            return False
        try:
            if self.carried_bandages() < 4 and (cloth := near("items", r"\bflag$")):
                if not re.search(r"knife|scissors|sharp rock|shears|scalpel|cleaver|machete|razor", str(self.ask("inv"))) and \
                        not get("sharp rock") and get("flaking rock"):
                    self.make("sharp rock")
                    self.ask("take sharp rock")  # with something in hand it lies on the ground
                if self.undisturbed(f"goto {cloth[0]}"):
                    self.apart("flag")
                    self.bandages(12)
                    if not any(BAG.search(t.split(" > ")[0]) for t in self.ask("gear").get("worn", [])):
                        self.make("makeshift sling")
                        self.wear_bag()
            blows = [float(m[1]) for t in self.ask("gear").get("weapons", []) if (m := re.search(r"Vs. Agile ([\d.]+)", t))]
            if max(blows, default=0) < 2.2:
                planks = near("items", r"(^|\d x )plank$")
                if not planks and (bench := near("features", "^(bench|wooden crate|pallet)$")):
                    self.smash(bench[0])
                    planks = bench
                if planks and self.undisturbed(f"goto {planks[0]} 1"):
                    self.make("pointy stick")
                    self.arm()
        except Died:
            raise
        except Stop as why:
            self.say(f"outfit: {why}")
        self.to_den()

    def campaign_step(self):
        """One rest, errand or trip; False when there is nothing left to do."""
        s = self.state()
        clock = f"{s['date'].split(', ')[-1]} {s['time']}"
        if any(c["dist"] <= 5 for c in self.hostiles(s)):  # started, or back from a mishap, with one of them right there
            self.fight(6)
            s = self.state()
        self.no_progress(s, clock)
        self.health_watch(s, clock)
        self.get_breath(s, clock)
        self.dead_weight(s)
        self.cool_off()
        s = self.state()
        if re.search("dehydr|parched", s["thirst"], re.I) and self.water_left() < .5 and \
                self.hours(s) - self.trips.get("dry_trip", -99) > 2:  # before all else: nobody heals without water
            self.trips["dry_trip"] = self.hours(s)
            self.say(f"--- {clock}: water first")
            self.water()
            return None
        bad = self.unfit(s)  # bruises hurt for days: with an empty store, whether to go in pain is a question and not a rule
        if bad and self.worst_hp(s) >= 3 and not (bad == "in pain" and self.food_left() < 2 and not self.dark(s, -1) and
                                                  not re.search("severe|intense|unmanage", s["pain"], re.I)):
            self.say(f"--- {clock}: resting, {bad}")
            dry = re.search("dehydr|parched", s["thirst"], re.I)
            lame = any("leg" in k and self.bars(v) < 1.5 for k, v in s["hp"].items())
            if dry or self.out_hours(s) and not lame and not re.search("severe|intense|unmanage", s["pain"], re.I) \
                    and "Depressants" not in str(s["effects"]):  # who limps out there does not come back
                self.water_low()
            if not self.in_den(self.state()):
                self.to_den()
            self.pass_time(120)
            return None
        self.do("look 14")  # for the fire watch: nobody goes out while the house burns
        if not self.away(s) and re.search("hungry|famish|starv|thirst|parched", s["hunger"] + s["thirst"], re.I):
            self.needs()  # nobody decides or walks well on an empty stomach
            s = self.state()
        self.outfit()
        self.care(s)
        if self.equip(self.state()):
            return None
        if self.no_lamp and not self.away(s) and "flashlight (off)" in str(self.ask("inv flashlight").get("inventory", [])):
            self.flashlight(True)  # one that was brought home since may shine
            self.flashlight(False)
            if not self.no_lamp:
                self.say("there is a working lamp again")
        self.day_report(s, clock)
        self.meet(self.state())
        self.water_low(2)
        if not self.dark(s, -1) and not (self.dusk() and self.clock(s) >= 17) and self.errand(s, clock):
            self.keep_save()
            return None
        if not self.breaker and not self.options():
            self.say(f"--- {clock}: nothing left on the map within reach")
            return False
        try:
            self.trip()
        except Died:
            raise
        except Stop as why:
            if "worth a trip" not in str(why):
                raise
            self.say(f"{why}: staying in")
            self.to_den()
            self.pass_time(120)  # by day too, or the same question comes back within the minute
            while self.dark(self.state()):
                self.pass_time(120)
        self.keep_save()
        return None

    def get_breath(self, s, clock):
        """Home with empty lungs: sit down behind shut doors before anything else. Whoever is winded drops his weapon,
        finds every load too heavy, and is caught while he changes his clothes."""
        if self.away(s) or self.bars(s["stamina"]) >= 3.5:
            return
        self.say(f"--- {clock}: out of breath, sitting down first")
        self.to_den()
        for _ in range(12):
            s = self.state()
            if self.bars(s["stamina"]) >= 4.5:
                break
            if self.hostiles(s, 8):
                self.fight(8)
                continue
            self.ask("act wait")
            self.ask("pick Wait a while")
            if not self.activity("pick 30 minutes"):
                self.do("act pause 30")
        self.arm()

    def day_report(self, s, clock):
        """Once a day, how the household does."""
        if self.trips.get("reported") == s["date"]:
            return
        self.trips["reported"] = s["date"]
        self.say(f"=== {clock}: {self.larder_told('of food')}, {self.water_left():.1f} L of water, "
                 f"{s.get('weight_feeling', 'weight unknown')}, worst of head and torso {self.worst_hp(s)} of 5 bars, {s['pain']}")

    def house(self, s):
        """What matters for whether to go out at all."""
        if self.breach():  # perhaps only a door he came in by
            self.lock_up()
        return (f"{self.describe(s, [])} {s['date'].split(', ')[-1]} {s['time']}, "
                f"{'dark: most enemies see only 3 tiles far' if self.dark(s) else 'daylight: enemies see 40 tiles far in the open'}"
                f", {s.get('weather')}. "
                + (f"THE HOUSE STANDS OPEN at @{hole[0]},{hole[1]}: enemies walk in there, and that is to be closed first, with heavy "
                   "furniture dragged into it. The house" if (hole := self.breach() or next(iter(self.gaps), None))
                   else "The locked house is safe and")
                + f" holds {self.larder_told('of food')} "
                f"({self.eaten()} are eaten a day) and {self.water_left():.0f} L of water. "
                f"The survivor is {s['hunger'] or 'fed'}, {s['thirst'] or 'not thirsty'}. "
                f"Bandages in the pocket: {self.carried_bandages()}."
                + (f" Body weight: {s['weight_feeling']}." if s.get("weight_feeling") else ""))

    def errand(self, s, clock):
        """By day: fetch food that was seen, or what grows wild, or rather stay in. @return whether he went."""
        now = self.hours(s)
        if now - self.trips.get("errand", -99) < 3:  # thought over already
            return False
        self.clear_larders()
        todo = {f"treasure_{i + 1}": a for i, a in enumerate(self.treasure_trips()[:3])}
        todo |= {f"fetch_{i + 1}": a for i, a in enumerate(self.food_spots()[:4])}
        todo |= {f"forage_{i + 1}": a for i, a in enumerate(self.wild_places()[:4])}
        todo |= {f"eggs_{i + 1}": a for i, a in enumerate(self.egg_rounds())}
        todo |= {f"wood_{i + 1}": a for i, a in enumerate(self.wood_rounds())}
        for _v, name, x, y, dist, risk in self.options():  # next door, or far out where few houses stand: worth a look by day too
            if (dist <= 4 or risk < 2) and not self.avoided(x, y) and sum(k.startswith("loot") for k in todo) < 4 and \
                    (facts := self.way_facts(x, y)):
                town = sum(max(abs(x - bx), abs(y - by)) <= 3 for bx, by in self.built) - 1
                todo[f"loot_{len(todo) + 1}"] = (f"search the {name}, never visited, {town} other buildings close round it, {facts}",
                                                lambda x=x, y=y, name=name: (self.keep_save(), self.visit(x, y, name)))
        if not todo:
            return False
        if self.water_left() < 5 and self.water_known():
            todo["water"] = self.WATER_TRIP, self.water_trip
        options = {k: a[0] for k, a in todo.items()}
        options["stay"] = "rest and heal in the house" + \
            ("" if self.trips.get("hours") == "day" else " until dark, when houses and shops can be looted unseen")
        choice = self.judge("day", self.house(s) + " More food in store is wanted, and good health.",
                            "What should the survivor do with this part of the day?", options, "stay", up=True)
        if at := re.fullmatch(r"([+-]?\d+),([+-]?\d+)", choice):  # a place picked by whoever watches
            x, y = (p // 24 + int(d) for p, d in zip(self.base_tile()[:2], at.groups()))
            options[choice] = "to the place picked by hand at " + choice
            todo[choice] = (options[choice], lambda: (self.keep_save(), self.picked_by_hand(x, y)))
        if choice not in todo:
            self.trips["errand"] = now
            return False
        self.say(f"--- {clock}: {options[choice][:150]}")
        todo[choice][1]()
        if not self.away(self.state()):  # what was brought goes into the pot and the stomach, not on the heap
            self.kitchen()
            if re.search("hungry|famish|starv", self.state()["hunger"], re.I):
                self.eat_up()
        return True

    def thin_out(self):
        """By day: lure the nearest of what is known to roam within four map tiles to the door of the house.
        What blocks every way out is beaten there one by one, never where it was met."""
        home = [p // 24 for p in self.base_tile()[:2]]
        now, bad = self.hours(self.state()), {}
        for h in self.trips["hazards"]:
            bad[h[0], h[1]] = bad.get((h[0], h[1]), 0) + self.left(h, now)
        near = sorted((max(abs(x - home[0]), abs(y - home[1])), -n, x, y) for (x, y), n in bad.items() if n >= 2)
        for dist, n, x, y in near:
            if not 1 <= dist <= 4 or any(max(abs(x - cx), abs(y - cy)) < 1 and now - when < 48
                                         for cx, cy, when in self.trips.get("lured", [])):
                continue
            said = "; ".join(self.hazard_text(h, now) for h in self.trips["hazards"] if (h[0], h[1]) == (x, y) and self.left(h, now) > 0)
            if self.judge("lure", self.house(self.state()) + f" {dist} map tiles from home were met: {said}.",
                          "Should the survivor walk there now, be seen on purpose and lead them to the door to fight there one by one?",
                          {"lure": "go and lure them: what is killed makes the next trips safer, but it costs breath, food and wounds, "
                                   "and what runs faster catches the survivor on the way",
                           "rest": "stay in the house and heal"}, "rest", grave=True) != "lure":
                return True  # thought over for these two hours
            self.say(f"--- {self.state()['time']}: luring what roams at ({x - home[0]:+d},{y - home[1]:+d}), danger {-n:.0f}")
            self.trips.setdefault("lured", []).append([x, y, round(now)])
            self.trips_file.write_text(json.dumps(self.trips))
            self.keep_save()
            try:
                before = self.killed
                if not self.hunt(f"{(x - home[0]) * 24} {(y - home[1]) * 24}", 1):
                    self.tame(x, y, 6 * (self.killed - before))
            except Died:
                raise
            except Stop as why:
                self.say(f"cut short: {why}")
            self.home()
            self.treat()
            self.pulp(12)
            return True
        return False

    def next_hunt(self, clock):
        """Hunt toward the best place that is not quiet yet."""
        home = [p // 24 for p in self.base_tile()[:2]]
        now = self.hours(self.state())
        for _v, name, x, y, dist, risk in self.options():
            dx, dy = x - home[0], y - home[1]
            for far in range(2, 1 + min(dist, 4)):  # nearest first
                at = [home[0] + round(dx * far / dist), home[1] + round(dy * far / dist)]
                if any(max(abs(at[0] - cx), abs(at[1] - cy)) < 1 and now - when < 36
                       for cx, cy, when in self.trips.get("cleared", [])):
                    continue
                self.say(f"--- {clock}: hunting toward the {name} ({dx:+d},{dy:+d}), risk {risk:.1f}")
                if self.hunt(f"{(at[0] - home[0]) * 24} {(at[1] - home[1]) * 24}", 1):
                    self.trips["cleared"].append([*at, round(now)])
                return True
        self.say("nothing left to hunt or to visit")
        return False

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
                    if any(re.search("zombie|skelet|zombear|amalgam", n) and "pulped" not in n for n in i["names"])]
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
        if failed:
            self.say(f"pulped the corpses on {len(failed)} tiles")

    def worth(self, name):
        """What a thing is worth carrying; a wrapper or a dirty box is judged by what is in it."""
        if " > " in name and "corpse" not in name and re.search(RUBBISH, name.split(" > ")[0], re.I):
            name = name.split(" > ", 1)[1]
        value = first_match(WORTH, name, None)
        return (6 if edible(name) else 0) if value is None else value

    @staticmethod
    def precious(name):
        """Whether it is one of the things no survivor leaves behind; the last name counts, a corpse is not the gun on it."""
        names = re.sub(r"\[[^\]]* L\]", "", name).split(" > ")  # 31.45 L is no calibre
        return any(PRECIOUS.search(n) and not CHEAP.search(n) for n in names if not n.lower().startswith("corpse"))

    def treasures(self):
        """The precious things that were seen and not taken, by map tile: {(x, y, z): [(at, [names])]}. What lies at home is ours."""
        store, found = self.store_tile() or self.base_tile(), {}
        for at, names in self.seen.items():
            x, y, z = map(int, at.split(","))
            fine = [self.short(re.sub(r"^\d+ x ", "", n)) for n in names if self.precious(n)]
            if fine and not (store and max(abs(store[0] - x), abs(store[1] - y)) <= 14) and \
                    f"{x // 24},{y // 24}" not in self.trips.get("owned", {}):
                found.setdefault((x // 24, y // 24, z), []).append((at, fine))
        return found

    def left_behind(self, why=""):
        """Say aloud what good things had to stay: an M4 and a Desert Eagle lay in the notes for a week and nobody was told."""
        x, y, _z = self.state()["pos"]
        told = self.trips.setdefault("treasure_told", {})
        for (tx, ty, _), spots in self.treasures().items():
            fine = ", ".join(n for _at, names in spots for n in names)
            if max(abs(tx - x // 24), abs(ty - y // 24)) <= 2 and told.get(f"{tx},{ty}") != fine:
                told[f"{tx},{ty}"] = fine
                self.say(f"LEFT BEHIND @{spots[0][0]}: {fine}" + (f" ({why})" if why else "") + "; it is fetched at the next chance")

    def snatch(self, radius):
        """On the way out: take what is precious and nearer to us than any enemy is to it."""
        x, y, z = self.state()["pos"]
        spots = [(max(abs(ax - x), abs(ay - y)), ax, ay, [n for n in names if self.precious(n)]) for at, names in self.seen.items()
                 for ax, ay, az in [map(int, at.split(","))] if az == z and f"{ax // 24},{ay // 24}" not in self.trips.get("owned", {})]
        store = self.store_tile()
        for far, ax, ay, fine in sorted(a for a in spots if a[3] and a[0] <= radius):
            s = self.state()
            if store and max(abs(store[0] - ax), abs(store[1] - ay)) <= 14 or any(
                    max(abs(s["pos"][0] + c["dx"] - ax), abs(s["pos"][1] + c["dy"] - ay)) <= far + 3 for c in self.hostiles(s)):
                continue
            if far <= 1 or self.undisturbed(f"goto @{ax},{ay} 1"):
                r = self.pick_up(ax, ay, [self.short(re.sub(r"^\d+ x ", "", n)) for n in fine])
                if got := [m.split("pick up: ")[1] for m in r.get("messages", []) if "pick up:" in m]:
                    self.say("snatched before leaving: " + ", ".join(got))
                    self.note_items(self.do("look 1"))

    def pick_up(self, x, y, names):
        """`take`, and what a player does when that fails: break the glass over it, or carry the rifle and bag the crowbar."""
        line = f"take @{x},{y} " + ", ".join(sorted(set(names)))
        r = self.do(line)
        if "cannot be reached" in r.get("error", "") and self.break_open(x, y):
            r = self.do(line)
        if "fits in no bag" in (told := f"{r.get('error', '')} {r.get('note', '')}"):
            long = [n for n in names if self.precious(n) and n.lower() in told.split("free your hands", 1)[1].lower()]
            if long and not self.hostiles(self.state(), 20):
                self.in_hand_instead(long[0])
        return r

    def break_open(self, x, y):
        """Smash the case that stands on the tile next to us; the noise is paid once, by day or night, for what lies in it."""
        px, py, _z = self.state()["pos"]
        if (x - px, y - py) not in self.STEPS or self.hostiles(self.state(), 20):
            return False
        case = next((f["name"] for f in self.do("look 2")["features"] if (f["dx"], f["dy"]) == (x - px, y - py)), "")
        if not re.search(r"\b(display case|glass|cabinet|vending|locker|safe)\b", case) or "broken" in case:
            return False
        for _ in range(6):
            self.ask("act smash")
            r = self.ask(f"act {self.STEPS[x - px, y - py]}")
            if r.get("category") not in (None, "DEFAULTMODE"):
                self.ask("act QUIT")
            if not any(f["name"] == case and (f["dx"], f["dy"]) == (x - px, y - py) for f in self.do("look 2")["features"]):
                self.say(f"broke the {case} @{x},{y} for what lies in it")
                return True
        self.say(f"LEFT BEHIND @{x},{y}: the {case} does not break")
        return False

    def in_hand_instead(self, name):
        """Carry home in hand what is too long for the bags, if the weapon held now fits into one."""
        before = self.plain(self.state()["wielding"])
        r = self.ask("wield " + name)
        entries = [re.sub(r"^>? *\d+: ", "", e) for e in r.get("menu", {}).get("entries", []) if "(disabled)" not in e]
        put = next((e for e in entries if e.startswith("Store")), None)
        if put:
            self.do("pick " + put.split("|")[0].strip())
        elif entries:
            self.ask("act QUIT")
        if name.lower() in self.state()["wielding"].lower():
            self.say(f"carrying the {name} in hand, it fits in no bag" + (f"; the {before} is in the bag" if put else ""))
        else:
            self.say(f"LEFT BEHIND: the {name} fits in no bag, and the {before} in hand fits in none either")

    def overload(self):
        """Over his limit every step costs breath, and a fight met without breath is lost: what stays is not for a rule to say."""
        load = int(re.sub(r"\D", "", str(self.state().get("carry", ""))) or 0)
        if load > 100:
            self.handback("load", f"he carries {load}% of what he can: every step costs breath, and a fight on the way finds him without any",
                          {"go": "on with it as it is, or after dropping something by hand"}, "", "go")

    def fetch_treasure(self, tile):
        """Go there for those things alone, and take them before anything else."""
        x, y, z = tile
        key = f"{x},{y}"
        tries = self.trips.setdefault("treasure_tries", {})
        tries[key] = [tries.get(key, [0])[0] + 1, self.hours(self.state())]
        self.trips_file.write_text(json.dumps(self.trips))
        here = self.state()["pos"]
        self.loot(f"{x - here[0] // 24} {y - here[1] // 24}")
        if tile not in self.treasures():
            tries.pop(key, None)

    def treasure_trips(self):
        """[(what it is, how to do it)], the richest first; given a rest after each try that failed."""
        now, here, out = self.hours(self.state()), self.state()["pos"], []
        for tile, spots in self.treasures().items():
            n, when = self.trips.get("treasure_tries", {}).get(f"{tile[0]},{tile[1]}", [0, -99])
            if tile[2] != here[2] or now - when < 12 * n or not (facts := self.way_facts(*tile[:2])):
                continue
            names = [n for _at, names in spots for n in names]
            out.append((len(names), f"fetch the {', '.join(names[:6])} seen there: weapons and armor like that decide later fights"
                        + (f"; {n} tries failed" if n else "") + f"; {facts}", lambda tile=tile: self.fetch_treasure(tile)))
        return [a[1:] for a in sorted(out, key=lambda a: -a[0])]

    def note_items(self, look):
        cx, cy, cz = look["center"]
        for dx in (-1, 0, 1):  # what lay within reach and is not listed any more has been taken or burned
            for dy in (-1, 0, 1):
                self.seen.pop(f"{cx + dx},{cy + dy},{cz}", None)
        for i in look["items"]:
            self.seen[f"{cx + i['dx']},{cy + i['dy']},{cz}"] = i["names"] + i.get("inside", [])
        home, wooden = self.base_tile(), self.trips.setdefault("wooden", {})
        if (store := self.store_tile()) and abs(store[2] - cz) <= 1:
            for f in look.get("features", []):
                x, y = cx + f["dx"], cy + f["dy"]
                if any(w in f["name"] for w in self.HEARTH) and 1 < max(abs(store[0] - x), abs(store[1] - y)) + abs(store[2] - cz) and \
                        max(abs(store[0] - x), abs(store[1] - y)) <= 20:
                    self.trips["hearth"] = [x, y, cz]
        if home and home[2] == cz and max(abs(home[0] - cx), abs(home[1] - cy)) <= 25:
            for at in [a for a in wooden if max(abs(n - c) for n, c in zip(map(int, a.split(",")), (cx, cy))) <= 1]:
                del wooden[at]
            for f in look.get("features", []):
                x, y = cx + f["dx"], cy + f["dy"]
                if re.search(self.WOODEN, f["name"]) and max(abs(home[0] - x), abs(home[1] - y)) <= 14:
                    wooden[f"{x},{y}"] = f["name"]

    WOODEN = r"wooden chair|^(coffee |pool )?table|desk|dresser|bookcase|wardrobe|stool|^bed( frame)?$|sofa|entertainment|" \
             r"^bench|crate|cupboard|^counter|glass front cabinet|speaker cabinet"  # what they hold stays on the floor

    GOGGLES = "night vision goggles"

    def goggles(self, on):
        """Night vision shows a dark house and nobody sees it, unlike a lamp. Answers whether they are on."""
        def lit():
            return f"{self.GOGGLES} (on" in str(self.ask("gear"))
        now = lit()
        if now == on or not now and self.GOGGLES not in str(self.ask("gear")):  # it has to be worn
            return now
        r = self.ask(f"use {self.GOGGLES}" + ("" if on else " (on"))
        if on and re.search("dead|0 charges|batter", str(r.get("messages"))) and not lit():
            if not self.reload(self.GOGGLES):
                self.say("the goggles have no battery left")
                return False
            self.ask(f"use {self.GOGGLES}")
        return lit()

    def flashlight(self, on):
        """Only for indoors at night: outside it shows the bearer to all who look that way."""
        if on == self.torch:
            return
        r = self.ask("use flashlight (" + ("off" if on else "on"))
        if on and "0 charges" in str(r.get("messages")) and self.reload("flashlight (off"):
            r = self.ask("use flashlight (off")
        if r.get("category") == "UILIST":  # some lamps have a menu
            r = self.ask("pick Turn o" + ("n" if on else "ff"))
        lit = " on" in str(r.get("messages")).lower() and "0 charges" not in str(r.get("messages"))
        if not lit if on else self.torch == "phone":
            lit = self.phone_light(on) and "phone"
        if on:
            if not lit and not self.no_lamp:
                self.say("no working lamp")
            self.no_lamp = self.trips["no_lamp"] = not lit
        self.torch = on and lit

    def phone_light(self, on):
        """A phone shines too, when the flashlight is empty."""
        r = self.ask("use smartphone" + ("" if on else " - Flashlight"))  # so it is called while it shines
        entry = next((e for e in r.get("menu", {}).get("entries", []) if f"Turn {'on' if on else 'off'} flashlight" in e
                      and "(disabled)" not in e), None)
        if not entry:
            self.close()
            return False
        r = self.ask("pick " + re.search(r"\d+", entry)[0])
        return "flashlight app" in str(r.get("messages"))

    def reload(self, name):
        """Load it with the first that fits; answers whether that worked."""
        r = self.ask("reload " + name)
        if not r.get("ok"):
            return False
        if r.get("category") == "UILIST" or "Choose ammo" in str(r.get("text", r)):
            return self.activity("act CONFIRM")
        if r.get("category") == "POPUP_WAIT":  # "You have nothing to reload"
            self.dismiss()
            return False
        return r.get("category") == "DEFAULTMODE"

    @contextmanager
    def lamp_at_home(self):
        """Behind the boarded windows the light may stay on while he looks for his things."""
        s, home = self.state(), self.base_tile()
        on = not self.torch and not s["outside"] and home and self.dark(s, -0.5) and \
            max(abs(home[0] - s["pos"][0]), abs(home[1] - s["pos"][1])) <= 25 and not self.hostiles(s, 15)
        if on:
            self.flashlight(True)
        try:
            yield
        finally:
            if on:
                self.flashlight(False)

    def glance(self, s, radius):
        """In a dark house a short flash of the light in every new corner, the rest from memory:
        a light that stays on is seen through the windows by the whole street."""
        at = tuple(s["pos"])
        far = not self.flashed or at[2] != self.flashed[2] or \
            max(abs(at[0] - self.flashed[0]), abs(at[1] - self.flashed[1])) >= 3
        if s["outside"] or not self.dark(s, -0.5) or not far or self.hostiles(s, 15):
            return self.do(f"look {radius}")
        self.flashed = at
        if self.goggles(True):
            return self.do(f"look {radius}")
        self.flashlight(True)
        try:
            return self.do(f"look {radius}")
        finally:
            self.flashlight(False)

    WAY_IN = re.compile(r"closed .*door|locked|window with(out)? curtains|boarded up (door|window)")

    def pry(self, at):
        """Lever a locked door or a window open. True when it stands open."""
        tool = next((n for n in ("Halligan bar", "crowbar") if n in str(self.ask("inv")["inventory"]) + self.state()["wielding"]), None)
        if not tool or not self.do(f"goto @{at[0]},{at[1]} 1")["ok"]:
            return False

        def there():
            look = self.do("look 3")
            return next((f["name"] for f in look["features"] if (look["center"][0] + f["dx"], look["center"][1] + f["dy"]) == at), "")

        what = there()
        for _ in range(6):
            x, y, _z = self.state()["pos"]
            if (at[0] - x, at[1] - y) not in self.STEPS or self.hostiles(self.state(), 12):
                return False
            before = len(self.messages)
            r = self.ask(f"use {tool}")
            if any("Pry where" in line for w in r.get("windows", []) for line in w["lines"]):
                self.activity("act " + self.STEPS[at[0] - x, at[1] - y])
            elif not r["ok"]:
                return False
            if (now := there()) != what or any("pry open" in m for m in self.messages[before:]):
                self.say(f"pried open: {what} @{at[0]},{at[1]}, now {now or 'gone'}")
                return True
        self.say(f"does not give: {what} @{at[0]},{at[1]}")
        return False

    def search(self, radius=20, text="", haul=False):
        self.flashed = None
        try:
            self.search_in(radius, text, haul)
        finally:
            self.flashlight(False)
            if not text:
                self.left_behind()

    def search_in(self, radius, text, haul):
        """Goals are weighed by worth over distance, from all that was noticed so far."""
        done, taken, doors, hidden, walked, bodies = set(), [], set(), set(), set(), set()
        start, inside, ring, shut, tried, missed = None, False, None, set(), 0, []
        bare = set() if text else self.uncovered()
        if self.base_file.exists():
            done.add(tuple(json.loads(self.base_file.read_text())[:2]))
        for _ in range(150):
            s = self.state()
            if self.hostiles(s, 15):
                self.fight()
                self.soothe()
                s = self.state()
                if bad := self.unfit(s):
                    self.snatch(radius)
                    raise Stop(f"leaving, {bad}: {self.describe(s, [])}")
                self.snatch(8)
                self.turn_back_from(s, self.hostiles(s))
                self.rest(20, 4, False)  # the next one comes soon, and meets us with breath
                s = self.state()
            look = self.glance(s, radius)
            self.note_items(look)
            cx, cy, z = look["center"]
            start = start or (cx, cy)
            inside = inside or not s["outside"]
            for f in look["features"]:
                at = (cx + f["dx"], cy + f["dy"])
                if f.get("dz"):
                    continue
                if self.WAY_IN.search(f["name"]):
                    shut.add(at)
                if re.search(r"\bdoor", f["name"]) and "open" not in f["name"] and "locked" not in f["name"]:
                    doors.add(at)
                elif CONTAINER.search(f["name"]) and f"{at[0]},{at[1]},{z}" not in self.seen:
                    hidden.add(at)
            # rooms behind open doors, corners the light did not reach
            gaps = [(cx + g["dx"], cy + g["dy"]) for g in look.get("unexplored", [])]
            gaps = [g for g in gaps if (cx, cy) != g and
                    all(max(abs(g[0] - x), abs(g[1] - y)) > 1 for x, y in walked)]
            goals = [(4, at, None) for at in doors] + [(5, at, []) for at in hidden]
            goals += [(3, at, None) for at in gaps]
            for key, names in self.seen.items():
                x, y, iz = map(int, key.split(","))
                if iz != z:
                    continue
                if (x, y) not in bodies and not text and any(map(BEARER.search, names)):
                    goals.append((7, (x, y), []))
                names = [re.sub(r"^\d+ x ", "", n) for n in names]
                wanted = [n for n in names if (text.lower() in n.lower() if text else self.worth(n))]
                if not text:
                    clothes = [n for n in names if self.dresses(n, bare)]
                    wanted += [n for n in clothes if n not in wanted]
                if not text:  # first of all what is never walked past, from across the house
                    wanted += [n for n in names if self.precious(n) and n not in wanted]
                if wanted:
                    goals.append((sum(9 if text else (self.worth(n) or 7) + 40 * self.precious(n) for n in wanted), (x, y), wanted))
            goals = [(value / (3 + max(abs(at[0] - cx), abs(at[1] - cy))), at, wanted)
                     for value, at, wanted in goals if at not in done
                     and max(abs(at[0] - start[0]), abs(at[1] - start[1])) <= radius]
            if not goals:
                if inside or text or tried >= 4:
                    break
                if ring is None:  # still outside: the door may be round the corner
                    x, y = start[0] // 24 * 24, start[1] // 24 * 24
                    ring = [(x + a, y + b) for a, b in ((1, 1), (12, 1), (22, 1), (22, 12), (22, 22), (12, 22), (1, 22), (1, 12))]
                if ring:
                    at = min(ring, key=lambda a: max(abs(a[0] - cx), abs(a[1] - cy)))
                    ring.remove(at)
                    self.do(f"goto @{at[0]},{at[1]} 2")
                    continue
                ways = [a for a in shut if a[0] // 24 == start[0] // 24 and a[1] // 24 == start[1] // 24]
                if not ways:
                    break
                tried += 1
                at = min(ways, key=lambda a: max(abs(a[0] - cx), abs(a[1] - cy)))
                shut.discard(at)
                if self.pry(at):
                    self.do(f"goto @{at[0]},{at[1]}")
                continue
            _value, at, wanted = max(goals, key=lambda g: g[:2])
            done.add(at)
            if wanted is None:
                walked.add(at)
            key = f"{at[0]},{at[1]},{z}"
            if wanted is not None and max(abs(at[0] - cx), abs(at[1] - cy)) <= 1:
                r = {"ok": True}
            else:
                r = self.do(f"goto @{at[0]},{at[1]}" + (" 1" if wanted is not None else ""))
            if r["ok"] and "stopped" in r:
                self.retries[at] = self.retries.get(at, 0) + 1
                if self.retries[at] < 4:
                    done.discard(at)
                    walked.discard(at)
                continue
            if not r["ok"] and wanted is not None:
                missed.append(at)
            if not r["ok"] or wanted is None:
                continue
            if not wanted:  # open now: what is in it shows in the next look
                bodies.add(at)
                done.discard(at)
            if wanted:
                short = self.short
                for name in [n for n in wanted if self.dresses(n, bare)]:
                    wanted.remove(name)
                    part = self.dresses(name, bare)
                    if part and self.activity(f"wear {short(name)}"):
                        bare.discard(part)
                        taken.append(short(name))
                        self.say(f"wearing the {short(name)}")
                if not wanted:
                    self.seen[key] = []
                    continue
                if int(re.sub(r"\D", "", str(self.state().get("carry", ""))) or 0) >= 95:  # near his limit only the best is worth the breath
                    wanted = [n for n in wanted if self.precious(n)]
                    if not wanted:
                        continue
                r = self.pick_up(*at, [short(n) for n in wanted])
                got = [m.split("pick up: ")[1] for m in r.get("messages", []) if "pick up:" in m]
                taken += got
                if f"{at[0] // 24},{at[1] // 24}" in self.trips.get("owned", {}):
                    break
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
        if missed:
            self.say("no way to: " + ", ".join(f"@{x},{y}" for x, y in missed[:8]))
        if not inside and not text:
            self.say("cut short: found no way in")

    # --- the base

    def base(self):
        x, y, z = self.do("state")["pos"]
        self.base_file.write_text(json.dumps([x, y, z]))
        self.say(f"the base is @{x},{y}")

    def home(self):
        if not self.base_file.exists():
            raise Stop("no base yet, set it with `auto base`")
        self.walk_to(json.loads(self.base_file.read_text()))

    chosen = False  # this way was judged worth its danger, with all that is known of it
    desperate = False  # out for water with none left: a dangerous way is better than none

    def round_to(self, goal, sides):
        """Step to another map tile beside @p goal, one not yet in @p sides; False if none is left or it is not near."""
        size, s = 24, self.state()
        x, y = (p // size for p in s["pos"][:2])
        if max(abs(goal[0] - x), abs(goal[1] - y)) != 1 or self.hostiles(s, 20):
            return False
        sides.add((x, y))
        near = [(goal[0] + i, goal[1] + j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j]
        for nx, ny in sorted(near, key=lambda n: abs(n[0] - x) + abs(n[1] - y)):
            if (nx, ny) in sides or max(abs(nx - x), abs(ny - y)) != 1:
                continue
            sides.add((nx, ny))
            self.travel(f"{nx - x} {ny - y}", self.state())
            if [p // size for p in self.state()["pos"][:2]] == [nx, ny]:
                self.say("no way in on that side: round to the next one")
                return True
        return False

    WIRE = "more likely than not a cut of 1 to 10 points, less what the clothes hold off"
    climbs = None  # whether he steps over wire, once that was asked

    def blocked(self, why, s, goal):
        """Nothing leads on to the map tile @p goal: whoever watches knows a way, or not. True to try again."""
        if (link := self.link(s, goal)) and self.climb_over(*link):
            return True
        over = self.wire(s, goal)
        answer = self.handback("way", why, {"go": "try again, after a step by hand", "home": "give it up, home"} | (
            {"over": "step over the barbed wire there: " + self.WIRE} if over else {}), self.describe(s, self.hostiles(s, 20)), "home")[0]
        return answer == "go" or answer == "over" and self.step_over(*over)

    def straight_on(self, s, goal):
        """Over open ground as far toward the map tile @p goal as can be seen from here, along the longer side."""
        (rx, ry), (px, py, _z), rows = s["map_radius"], s["pos"], s["map"]
        dx, dy = goal[0] - px // 24, goal[1] - py // 24
        dx, dy = (0, (dy > 0) - (dy < 0)) if abs(dy) > abs(dx) else ((dx > 0) - (dx < 0), 0)
        for far in range(ry if dy else rx, 2, -1):
            if rows[ry + far * dy][rx + far * dx] in ".`" and self.do(f"goto {far * dx} {far * dy}")["ok"] and self.state()["pos"] != s["pos"]:
                return

    def over_wire(self, s, goal, target, rule="round"):
        """Step over the wire toward the map tile @p goal, if there is some and that is wanted. Whether he is across."""
        if (link := self.link(s, goal)) and self.climb_over(*link):  # costs seconds and no blood
            return True
        if (over := self.wire(s, goal)) and self.climbs is None:  # thought over once, for every fence on the way
            self.climbs = self.trips.get("climbs") and self.worst_hp(s) >= 3 or self.handback("fence", f"barbed wire is in the way to {target}", {
                "over": "step over it, here and wherever it is in the way: " + self.WIRE,
                "round": "look for a way around, which can take long and may not be there"},
                self.describe(s, self.hostiles(s, 20)), rule)[0] == "over"
            self.trips["climbs"] = self.climbs or self.trips.get("climbs", False)  # and on later trips, while he is well
        return bool(over and self.climbs and self.step_over(*over))

    LINKS = "chain link fence"

    def links(self):
        """The tiles of chain link fence in sight, as offsets: no step leads over them, but hands do."""
        return {(f["dx"], f["dy"]) for f in self.ask("look 25 " + self.LINKS).get("features", []) if f["name"] == self.LINKS}

    def climb_over(self, at, way):
        """Over the chain link fence beside the tile @p at: some five seconds up, one step down. Whether he is across."""
        if self.state()["pos"][:2] != at and not self.do(f"goto @{at[0]},{at[1]}")["ok"] or self.state()["pos"][:2] != at:
            return False
        for _ in range(4):  # hands slip, the more so when out of breath
            r = self.ask("act examine")
            for answer in ("act " + way, "act YES", "act YES"):  # the second one puts away what takes both hands
                if r.get("category") is None and answer == "act YES":
                    break
                r = self.ask(answer)
            if self.state()["pos"][:2] != at:
                self.do("act " + way)
                self.say(f"climbed over the fence, now at {self.state()['pos']}")
                return True
            if self.hostiles(self.state(), 1):
                break
        return False

    def fence_out(self, s, foes):
        """(steps, where to stand, which way) for the nearest chain link fence that all of @p foes stay behind, if there is
        time to climb it before the first of them is there."""
        if any(self.bars(v) < 2 for k, v in s["hp"].items() if "arm" in k) or self.bars(s["stamina"]) < 1 or not (links := self.links()):
            return None
        (rx, ry), (px, py, _z), found = s["map_radius"], s["pos"], []
        steps = self.spread(s, [(0, 0)])
        for x, y in links:
            for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                n, (bx, by) = steps.get((x - dx, y - dy), 99), (x + dx, y + dy)
                if n > 10 or (x + dy, y + dx) not in links or (x - dy, y - dx) not in links or abs(bx) > rx or abs(by) > ry or \
                        s["map"][by + ry][bx + rx] not in ".`'," or any((c["dx"] - x) * dx + (c["dy"] - y) * dy >= 0 for c in foes):
                    continue
                if min(max(abs(x - dx - c["dx"]), abs(y - dy - c["dy"])) - 1 - (n + 6) * self.pace(c) for c in foes) > 0:
                    found.append((n, [px + x - dx, py + y - dy], self.STEPS[dx, dy]))
        return min(found) if found else None

    def wire(self, s, goal):
        """The nearest place to step over a fence of wire toward the map tile @p goal: where to stand, and which way."""
        return self.across(s, goal, {(x - s["map_radius"][0], y - s["map_radius"][1]) for y, row in enumerate(s["map"])
                                     for x, ch in enumerate(row) if ch == "^"})

    def link(self, s, goal):
        """The same for a chain link fence, which is climbed without harm."""
        return self.across(s, goal, self.links())

    @staticmethod
    def across(s, goal, line):
        """Where to stand, and which way, to get over the nearest part of @p line toward the map tile @p goal."""
        (rx, ry), (px, py, _z), rows, ground = s["map_radius"], s["pos"], s["map"], ".`',\""
        found = []
        for dx, dy, way in ((0, goal[1] - py // 24, "UP" if goal[1] < py // 24 else "DOWN"),
                            (goal[0] - px // 24, 0, "LEFT" if goal[0] < px // 24 else "RIGHT")):
            dx, dy = (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)
            for x, y in line if dx or dy else ():
                if abs(x) < rx and abs(y) < ry and rows[y - dy + ry][x - dx + rx] in ground + "@" and \
                        rows[y + dy + ry][x + dx + rx] in ground and {(x + dy, y + dx), (x - dy, y - dx)} <= line:  # across the way
                    found.append((max(abs(x - dx), abs(y - dy)), [px + x - dx, py + y - dy], way))
        return min(found)[1:] if found else None

    def step_over(self, at, way):
        """Over the wire beside the tile @p at. False if it is something else, or he did not get there."""
        if self.state()["pos"][:2] != at and not self.do(f"goto @{at[0]},{at[1]}")["ok"] or self.state()["pos"][:2] != at:
            return False
        r = self.ask("act " + way)
        if r.get("category") == "YESNO":
            fence = re.search(r"Really step into (?:\w+ ){0,3}fence", " ".join(re.findall(r"\w+", self.question(r))))
            self.ask("act YES" if fence else "act NO")
            if not fence:
                return False
        self.do("act " + way)
        now = self.state()
        self.say(f"over the fence, now at {now['pos']}: " + "; ".join(n for n in r.get("messages", []) + now.get("messages", []) if "cut" in n))
        return now["pos"][:2] != at

    def travel(self, target, s, must=False):
        """Around the places marked as dangerous if there is a way; what is there sees little by night."""
        while s["pos"][2] < 0:  # no way leads anywhere from a basement
            self.climb(s, 0)
            s = self.state()
        r = self.do("travel " + target)
        if not r["ok"] and "'anyway'" in r["error"] and (must or self.desperate or self.chosen or self.dark(s)):
            r = self.do(f"travel {target} anyway")
        if "deep water" in r.get("stopped", ""):  # it draws a straight line even across a pond
            self.ashore(s)
            r = self.do("travel " + target)
        return r

    def ashore(self, s):
        """Out of the water by the shallow tiles, to the nearest land."""
        rx, ry = s["map_radius"]
        land = sorted((max(abs(x - rx), abs(y - ry)), x - rx, y - ry) for y, line in enumerate(s["map"])
                      for x, ch in enumerate(line) if ch in ".`'," and all(
                          c in ".`'," for row in s["map"][max(0, y - 1):y + 2] for c in row[max(0, x - 1):x + 2]))
        return any(self.do(f"goto {x} {y}")["ok"] for _far, x, y in land[:8])

    def note_stairs(self, s):
        """Remember the stairs on the map in @p s: {tile: 1 up, -1 down}."""
        known, (rx, ry), (px, py, pz) = self.trips.setdefault("stairs", {}), s["map_radius"], s["pos"]
        for j, row in enumerate(s["map"]):
            for i, c in enumerate(row):
                if c in "<>":
                    known[f"{px + i - rx},{py + j - ry},{pz}"] = 1 if c == "<" else -1
        return known

    def climb(self, s, z):
        """One floor toward @p z, by the nearest stairs seen so far."""
        px, py, pz = s["pos"]
        way = 1 if z > pz else -1
        found = []
        for at, up in self.note_stairs(s).items():
            x, y, level = map(int, at.split(","))
            if level == pz and up == way:
                found.append((max(abs(x - px), abs(y - py)), x, y))
        for _far, x, y in sorted(found)[:4]:
            if self.state()["pos"][:2] != [x, y] and not self.do(f"goto @{x},{y}")["ok"]:
                continue
            self.do("act " + ("LEVEL_UP" if way > 0 else "LEVEL_DOWN"))
            now = self.state()
            if now["pos"][2] != pz:
                self.note_stairs(now)
                self.trips_file.write_text(json.dumps(self.trips))
                return
        raise Stop("that is on another floor, and no stairs " + ("up" if way > 0 else "down") + " are known here")

    def to_floor(self, tile):
        """In the house, but upstairs or downstairs of @p tile: take the stairs. Whether he is on its floor now."""
        for _ in range(4):
            s = self.state()
            if not tile or tile[2] == s["pos"][2]:
                return True
            if max(abs(tile[i] - s["pos"][i]) for i in (0, 1)) > 25:
                return False
            self.climb(s, tile[2])
        return False

    def walk_to(self, pos):
        """To a tile by its absolute position, however far."""
        x, y, z = pos
        smoke, been = 0, {}
        for _ in range(60):
            s = self.state()
            px, py, pz = s["pos"]
            if (px, py, pz) == (x, y, z):
                return
            been[px, py] = been.get((px, py), 0) + 1
            if been[px, py] in (2, 4) and pz == 0:  # to and fro inside a fence: up to it, straight on, and over
                goal = x // 24, y // 24
                if not self.wire(s, goal) and not self.link(s, goal):
                    self.straight_on(s, goal)
                    s = self.state()
                if self.over_wire(s, goal, f"@{x},{y}", "over"):
                    continue
            if self.hostiles(s, 15):
                self.delayed(s, f"to @{x},{y}" + (" (home)" if [x, y, z] == list(self.base_tile() or ()) else ""))
                if self.fight() != "alone":
                    continue
            if pz != z and (pz < 0 or max(abs(x - px), abs(y - py)) <= 24):
                self.climb(s, z)
                continue
            far = (x // 24 - px // 24, y // 24 - py // 24)
            r = None
            if max(abs(x - px), abs(y - py)) <= 55 and pz == z:
                r = self.do(f"goto @{x},{y}")
            if (not r or not r["ok"]) and far != (0, 0):
                leg = self.past_fences((x // 24, y // 24)) or f"{far[0]} {far[1]}"
                r = self.travel(leg, s, True)
                if "cannot reach" in " ".join(r.get("messages", [])) and self.state()["pos"] == s["pos"] and self.fenced(leg):
                    continue
            if (not r or not r["ok"]) and max(abs(x - px), abs(y - py)) <= 55 and pz == z:
                # smoke of the own oven lies on the tile: beside it will do, or a few minutes until it is gone
                r = self.do(f"goto @{x},{y} 1")
                if r["ok"] and self.state()["pos"] != s["pos"]:
                    continue
                if smoke < 8:
                    smoke += 1
                    self.do("act pause 60")
                    continue
                if r["ok"]:
                    return
            if not r or not r["ok"]:
                raise Stop("no way there: " + (r["error"] if r else "?"))
            if "deep water" in r.get("stopped", ""):
                self.ashore(s)
            if (now := self.state())["pos"] == s["pos"]:
                self.clear_way(now)
        raise Stop("could not get there")

    # raw thing, dish, and whether it is worth a fire of its own; what keeps for years waits for one
    DISHES = [("large slab of uncut bacon", "uncooked bacon", True), ("uncooked bacon", "bacon", True),
              ("chunk of poultry", "cooked poultry", True), ("chunk of meat", "cooked meat", True),
              ("fillet of fish", "cooked fish", True), ("chunk of porkbelly", "cooked fatty meat", True),
              ("scrap of meat", "cooked scrap of meat", False), ("scrap of poultry", "cooked scrap of poultry", False),
              ("scrap of fish", "cooked scrap of fish", False), ("wild vegetables", "cooked wild vegetables", True),
              (r"(?<!boiled )(?<!fried )(?<!scrambled )(?:(?!boiled |fried |scrambled )[a-z]+ ){0,2}egg\b(?! carton)", "boiled egg", True),
              ("uncooked TV dinner", "cooked TV dinner", True), ("raw (?:macaroni|spaghetti)", "boiled noodles", False),
              ("raw potato", "boiled potato", True), ("dried lentils", "cooked lentils", False),
              ("bread flour", "flatbread", True), (r"(?<!bread )flour", "flatbread", True),
              ("handfuls? of elderberries", "cooked elderberries", True),
              ("Handful of shelled hickory nuts", "Handful of roasted hickory nuts", True)]
    # what the game itself calls toxic before it is cooked
    TOXIC_RAW = r"(?<!cooked )(?:elderberr|fiddlehead|bamboo shoot)|\bsnails?\b|frog's eggs|\broe\b|^[\d ]*morel mushroom|slime glob"
    NUT, NUTS = 30, r"(?<!shelled )(?<!roasted )hickory nuts?\b"  # grams in a handful; those still in the shell
    FLOUR = 12.5  # grams in a spoon
    HEARTH = "oven", "fireplace", "wood stove", "brazier", "fire ring"

    def at_hand(self, pattern, radius=1):
        """How many of those lie within reach, in boxes too, without the rotten."""
        look, n = self.ask(f"look {radius}"), 0
        for i in look["items"]:
            for text in i["names"] + i.get("inside", []):
                for m in re.finditer(rf"(?:(\d+) (?:x )?|([\d.]+)(m?)L |([\d.]+)lbs )?(?<!cooked )(?:\b{pattern})([^,>]*)", text):
                    much = float(m[2]) / (250 if m[3] else .25) if m[2] else int(m[1] or 1)  # a portion is 250 mL
                    if m[4] and "flour" in pattern:
                        much = float(m[4]) * 453.6 / self.FLOUR
                    elif m[4] and "nuts" in pattern:
                        much = round(float(m[4]) * 453.6 / self.NUT)
                    n += int(much) * ("rotten" not in m[5])
        return n

    def to_cook(self):
        return [(self.at_hand(raw), raw, dish, own) for raw, dish, own in self.DISHES if self.at_hand(raw) and not self.too_few(raw, dish)]

    def too_few(self, raw, dish):
        """Whether it cannot be cooked: not enough for one helping, as 15 sparrow eggs where a boiled egg takes 17, or no pan."""
        name = re.sub(r"^\d+ ", "", dish)
        why = str((self.ask(f"recipes {name}").get("cannot_make") or {}).get(name, ""))
        if re.search("food cooking of [2-9]", why):  # no pan for it: a spear holds no berries
            return True
        why = why.partition("components are missing:")[2]
        return bool(why and re.search(raw, why))

    def wood_on(self, tile):
        look = self.ask("look 1")
        at = [int(n) - c for n, c in zip(tile[1:].split(","), look["center"])]
        text = "; ".join(n for i in look["items"] if [i["dx"], i["dy"]] == at for n in i["names"] if "burnt" not in n)
        return sum(int(m[1] or 1) * {"plank": 3, "wooden panel": 9}.get(m[2], 1)
                   for m in re.finditer(r"(?:(\d+) x )?(splintered wood|small wood block|plank|wooden panel|stick)", text))

    def feed(self, tile, wood):
        """Carry wood to the hearth until that much lies there, a plank counts for three."""
        weapon = self.state()["wielding"]
        try:
            return self.feed_on(tile, wood)
        finally:
            if weapon != "nothing" and self.plain(self.state()["wielding"]) != self.plain(weapon):
                self.recover(self.plain(weapon))  # a plank takes both hands
                self.at_base()

    BILLETS = ("splintered wood", "small wood block", "straight stick")  # a fire burns all that lies in it, so these are counted out

    def lay(self, tile, wood, kind):
        """Put that kind of wood on the hearth up to the amount, and the rest at his feet for the next fire."""
        if kind not in self.BILLETS:
            self.ask(f"drop {tile} {kind}")
            self.activity("state")
            return
        self.ask(f"drop {tile} {max(1, wood - self.wood_on(tile))} {kind}")
        self.activity("state")
        if self.ask(f"inv {kind}").get("inventory"):
            self.ask(f"drop {kind}")
            self.activity("state")
        self.note_items(self.do("look 2"))

    def feed_on(self, tile, wood):
        failed = set()
        self.lamp_check()
        for kind in self.BILLETS:  # what he carries comes first
            if self.wood_on(tile) < wood and self.ask(f"inv {kind}").get("inventory"):
                self.lay(tile, wood, kind)
        while (have := self.wood_on(tile)) < wood:
            self.note_items(self.do("look 25"))
            cx, cy, cz = self.state()["pos"]
            todo = []
            for at, names in self.seen.items():  # in the other rooms too
                x, y, z = (int(n) for n in at.split(","))
                away = max(abs(x - cx), abs(y - cy))
                if z == cz and away <= 25 and f"@{x},{y}" != tile and (x, y) not in failed:
                    todo += [(away, x, y, kind) for kind in self.BILLETS + ("plank", "wooden panel")
                             if any(re.match(rf"(\W*\s)?(\d+ x )?{kind}", n) for n in names)]
            todo.sort()
            if not todo:
                return False
            _d, x, y, kind = todo[0]
            self.undisturbed(f"goto @{x},{y} 1")
            self.seen.pop(f"{x},{y},{cz}", None)
            self.note_items(self.do("look 2"))
            if kind not in str(self.seen.get(f"{x},{y},{cz}")):  # the note was old; what lies in reach may be the burnt rest
                continue
            r = {"ok": False}
            if kind in self.BILLETS:
                r = self.ask(f"take @{x},{y} {kind}")
                self.activity("state")
            if not r["ok"]:  # too long for any bag
                held = self.state()
                if held["wielding"] != "nothing":
                    self.dropped[self.plain(held["wielding"])] = held["pos"]
                r = self.ask(f"wield @{x},{y} {kind}")
                if not r["ok"]:
                    r = self.ask(f"wield {kind}")
                if "Stop wielding" in str(r.get("menu")):
                    r = self.ask("pick Drop item")
            self.at_base()
            self.lay(tile, wood, kind)
            if self.wood_on(tile) <= have:
                failed.add((x, y))
                self.close()
        return True

    def lamp_check(self):
        """At home in the dark: the batteries last a few hours, and in the dark he finds nothing."""
        if self.torch and self.ask("state").get("light") not in ("bright", "lit"):
            self.torch = False
            self.flashlight(True)

    def burning(self):
        """Whether the game counts a fire near enough to cook on."""
        r = self.ask("recipes cooked meat")
        return "nearby fire" not in str(r.get("cannot_make", {}).get("cooked meat", ""))

    def firewood(self):
        """Break up the nearest wooden furniture known in the house; false if there is none or it holds."""
        self.lamp_check()
        for _ in range(9):
            look = self.do("look 15")
            self.note_items(look)
            x, y, _z = look["center"]
            near = sorted((max(abs(a - x), abs(b - y)), a - x, b - y)
                          for a, b in (map(int, k.split(",")) for k in self.trips.get("wooden", {}))
                          if (a, b) not in self.holds)
            if not near:
                if self.walk_rooms():
                    continue
                return False
            _d, dx, dy = near[0]
            if any((f["dx"], f["dy"]) == (dx, dy) for f in look["features"]):
                break
            self.undisturbed(f"goto @{x + dx},{y + dy} 1")  # in another room
            if self.state()["pos"][:2] == [x, y]:
                self.trips["wooden"].pop(f"{x + dx},{y + dy}", None)
        else:
            return False
        self.smash(f"@{x + dx},{y + dy}")
        self.note_items(self.do("look 8"))
        look = self.do("look 15")
        gone = not any((look["center"][0] + f["dx"], look["center"][1] + f["dy"]) == (x + dx, y + dy) for f in look["features"])
        if not gone:
            self.holds.add((x + dx, y + dy))
        self.at_base()
        return gone or any((a, b) not in self.holds for a, b in (map(int, k.split(",")) for k in self.trips["wooden"]))

    def walk_rooms(self):
        """Look into the rooms of the house for wooden furniture, once in six hours; whether some is known now."""
        home, now = self.base_tile(), self.hours(self.state())
        if not home or 0 <= now - self.trips.get("rooms", -99) < 6 or self.bars(self.state()["stamina"]) < 3 or self.hostiles(self.state(), 20):
            return False
        self.trips["rooms"] = now
        tiles = [(x, y) for x, y, z in (map(int, k.split(",")) for k in self.seen)
                 if z == home[2] and max(abs(x - home[0]), abs(y - home[1])) <= 9]
        been = [tuple(home[:2])]
        while tiles and len(been) < 6 and not self.trips.get("wooden"):
            far = lambda t: min(max(abs(t[0] - a), abs(t[1] - b)) for a, b in been)
            goal = min((t for t in tiles if far(t) >= 6), default=None, key=lambda t: max(abs(t[0] - home[0]), abs(t[1] - home[1])))
            if not goal:
                break
            been.append(goal)
            self.undisturbed(f"goto @{goal[0]},{goal[1]} 1")
            if self.state()["outside"]:  # this is no room
                self.at_base()
                continue
            self.note_items(self.do("look 10"))
        self.keep_notes()
        self.at_base()
        return bool(self.trips.get("wooden"))

    def light(self, tile, wood=4):
        """A fire on the hearth with that much wood."""
        while not self.feed(tile, wood) and not self.wood_on(tile):
            if not self.firewood():
                raise Stop("no wood in the house")
        for _ in range(4):
            hx, hy = (int(n) for n in tile[1:].split(","))
            x, y, _z = self.state()["pos"]
            if (hx - x, hy - y) not in self.STEPS:  # called away meanwhile; never strike a light anywhere else
                self.at_base()
                x, y, _z = self.state()["pos"]
                if (hx - x, hy - y) not in self.STEPS:
                    raise Stop("not beside the hearth, so no fire is lit")
            if self.burning():
                return
            r = self.ask("use lighter")
            if "Light where" in self.question(r):
                self.ask("act " + self.STEPS[hx - x, hy - y])
            self.activity("state")
        raise Stop("the fire does not catch")

    def pour(self, lines):
        """What was made goes into the biggest thing in the menu that is neither pot nor bag to wear."""
        sizes = {}
        for line in lines:
            if m := re.match(r"\W*(?:\w )?\W*(?:\d+ )?([a-z].*?)\s{2,}([\d.]+) L", line):
                if not re.search(r"\bpan|\bpot\b|tin can|coffee|organi|duffel", m[1]):
                    sizes[m[1]] = float(m[2])
        if sizes and self.choose(re.escape(max(sizes, key=sizes.get).removesuffix("s")), self.ask("act DOWN")):
            return self.ask("state")
        r = self.ask("state")
        if r.get("category") == "UILIST":  # back in the menu whose first line is to drink it
            r = self.ask("pick Pour into a container")
        return self.ask("act CONFIRM") if r.get("category") == "INVENTORY" else r  # it lists only what can hold it

    def bring_water(self):
        """Water put down elsewhere in the house, as behind the door of the den, is carried to the hearth."""
        bx, by, bz = self.base_tile()
        for at, names in list(self.seen.items()):
            x, y, z = (int(n) for n in at.split(","))
            full = {m[1] for n in names if (m := re.match(r"(?:\d+ x )?([a-z][a-z \d.]*?)\W* > (?:[\d.]+ ?m?L )?(?:clean )?water$", n))}
            if z == bz and full and 1 < max(abs(x - bx), abs(y - by)) <= 14:
                self.undisturbed(f"goto @{x},{y} 1")
                self.undisturbed(f"take @{x},{y} " + ", ".join(sorted(full)))
                self.note_items(self.do("look 2"))
                self.at_base()
                self.ask("drop " + ", ".join(sorted(full)))
                self.activity("state")
                self.say("brought water to the hearth: " + ", ".join(sorted(full)))

    def roast(self, tile, dish):
        """Make that dish and keep the fire going for it. Answers whether it is done."""
        name = re.sub(r"^\d+ ", "", dish)
        why = str((self.ask(f"recipes {name}").get("cannot_make") or {}).get(name, ""))
        if "components are missing" in why and f"in progress {name}" not in str(self.ask("look 1 in progress").get("items")):
            raise Stop(f"too little for {dish}, no fire is lit")  # six small eggs make one dish
        for _ in range(8):
            if self.storm_at_work():
                return False
            self.light(tile, 3)  # all that lies in a fire burns at the same time, so a small one lasts longer on the same wood
            if self.make(dish):
                return True
        return False

    def cook(self, told=False):
        """Light the hearth beside the store, cook what is raw there, and boil water with what is left of the fire."""
        self.home()
        with self.lamp_at_home(), self.coat_off(self.THICK):
            self.bring_water()
            self.at_base()
            x, y, _z = self.state()["pos"]
            look = [f for word in self.HEARTH for f in self.ask(f"look 1 {word}").get("features", [])]
            self.trips["hearthless"] = not look
            if look:
                return self.cook_on(f"@{x + look[0]['dx']},{y + look[0]['dy']}")
        if not self.cook_apart(told):
            self.purify()

    POTS = r"(?:\d+ x )?((?:[a-z]+ )*(?:tin can|pot|saucepan|kettle|frying pan))$"  # only an empty one boils

    def cook_apart(self, told=False):
        """The fire may burn elsewhere at home, as outside the door of a cellar: what is to be cooked goes there and comes back.
        False if there is no such fire, nothing to cook, or this is not the time for it."""
        at, s, now = self.trips.get("hearth"), self.state(), self.hours(self.state())
        food = self.to_cook()
        if not at or not food and self.glasses(False) < 4 or not told and 0 <= now - self.trips.get("cook_later", -99) < 3:
            return False
        what = ", ".join(f"{n} {re.sub(r'[(].*?[)]', '', dish)}" for n, _raw, dish, _own in food) or "raw water to boil"
        if self.hostiles(s, 20) or not told and self.judge(
                "cook", f"{s['time']}, {s.get('weather')}. {self.describe(s, [])} The fire place is {max(abs(at[0] - s['pos'][0]), abs(at[1] - s['pos'][1]))} steps from the "
                f"store{', up the stairs' if at[2] > s['pos'][2] else ''}; if it is outdoors, its light and smoke can be seen from far in the dark, "
                f"and rain puts it out. Ready to eat at home: {self.larder_told()}. Could be cooked: {what}.",
                "Carry the food to the fire place now and cook there? It takes an hour or two.",
                {"cook": "take it there, cook, and bring it back", "later": "not now; think of it again in three hours"}, "later") != "cook":
            self.trips["cook_later"] = now
            return False
        names, wet = [], self.glasses(False) >= 1
        for i in self.ask("look 1")["items"]:
            for n in i["names"] if (i["dx"], i["dy"]) == (0, 0) else []:
                plain = re.sub(r"^\d+ x |^[\d.]+ ?(?:m?L|lbs) ", "", n)
                if re.match(self.POTS, n) or "rotten" not in n and (
                        any(re.search(r"(?<!cooked )\b" + raw, n) for _n, raw, _dish, _own in food)):
                    names.append(plain.split(" > ")[0])
                elif re.search(r"> [\d.]+ ?m?L water" if wet else r"> [\d.]+ ?m?L clean water", n):
                    if wet or not any("bottle" in m or "jar" in m for m in names):  # one is enough for the pot
                        names.append(plain.split(" > ")[0])
        self.ask("haul " + ", ".join(dict.fromkeys(names)))
        try:
            self.to_floor(at)
            self.undisturbed(f"goto @{at[0]},{at[1]} 1")
            s = self.state()
            self.ask("haul")
            if s["pos"][2] != at[2] or max(abs(at[0] - s["pos"][0]), abs(at[1] - s["pos"][1])) != 1:
                self.say("did not get to the fire place with it")
                return True
            self.trips["at_fire"] = self.fire_side = s["pos"]
            if not any(self.ask(f"look 1 {word}").get("features") for word in self.HEARTH):
                del self.trips["hearth"]
                self.say("the fire place is gone")
                return True
            self.cook_on(f"@{at[0]},{at[1]}")
        finally:
            self.fire_side, fled, self.sheltering = None, self.sheltering, False
        if fled:  # the food waits out there: an hour later it is fetched, or cooked on
            self.at_base()
            self.trips["cook_later"] = now = self.hours(self.state())
            self.say("went in from the storm, the food stays at the fire for now")
            self.pass_time(60)
            self.trips["cook_later"] = now - 2
        self.from_fire()
        return True

    def from_fire(self):
        """Bring home what was carried to the fire place; the wood stays there."""
        at = self.trips.get("at_fire")
        if not at or self.hostiles(self.state(), 20):
            return
        self.to_floor(at)
        self.undisturbed(f"goto @{at[0]},{at[1]}")
        if self.state()["pos"] != at:
            return
        here = [n for i in self.ask("look 1")["items"] if (i["dx"], i["dy"]) == (0, 0) for n in i["names"]]
        names = [re.sub(r"^\d+ x |^[\d.]+ ?(?:m?L|lbs) ", "", n).split(" > ")[0] for n in here
                 if not re.search(r"splintered wood|plank|wood block|stick$|twig|log$|ash|rock$", n)]
        if names:
            self.ask("haul " + ", ".join(dict.fromkeys(names)))
            self.to_floor(self.store_tile())
            self.at_base()
            self.ask("haul")
        if self.state()["pos"] == self.store_tile() or not names:
            del self.trips["at_fire"]
            self.say("brought home from the fire place: " + (", ".join(names) or "nothing"))

    def cook_on(self, tile):
        """Cook what is raw in reach on the hearth on that tile, and boil water with what is left of the fire."""
        with self.lamp_at_home(), self.coat_off(self.THICK):
            made = []
            self.sip(tile)
            # a fire that went out leaves the food half done: that comes first, it holds all that went into it
            lying = str(self.ask("look 1 in progress").get("items"))
            for dish in {dish for _raw, dish, _own in self.DISHES if f"in progress {dish}" in lying}:
                made += [f"the half done {dish}"] * self.roast(tile, dish)
            for raw, dish, _own in self.DISHES:
                n = self.at_hand(raw)  # asked as it comes: the slices come before the frying
                n = min(n, 4) if dish == "boiled noodles" else min(n, 20) if "berries" in dish else n  # cooked they keep no longer
                if "nuts" in dish:  # 24 minutes a handful: by day only what is needed now, in the evening until bedtime
                    clock = self.clock(self.state())
                    n = min(n, max(3, int((23 - clock) / .4)) if clock >= 17 else
                            3 if self.food_left() - self.trips.get("unroasted", 0) < 1 else 0)
                if dish == "flatbread":  # 11 spoons and two glasses each
                    n = min(n // 11, 3)
                need = {"boiled noodles": 1, "flatbread": 2}.get(dish, 0)  # glasses for each
                if n and self.glasses(True) < need * n:
                    if self.glasses(False):
                        self.boil(tile, 16)
                    n = min(n, self.glasses(True) // need)
                most = 1 if dish == "flatbread" else 20 if "nuts" in dish or "berries" in dish or dish == "bacon" else 4
                while n > 0:
                    some = min(n, most)
                    try:
                        done = self.roast(tile, f"{some} {dish}")
                    except Stop as e:
                        if some > 1:  # two kinds of egg do not go in one pot
                            most = some // 2
                            continue
                        self.say(str(e))
                        break
                    if not done:
                        break
                    n -= some
                    made.append(f"{some} {dish}")
            if self.glasses(False) >= 4:
                self.boil(tile, 16)
            self.arm()
        self.say("cooked: " + (", ".join(made) or "nothing"))

    def cool_off(self):
        """Heat takes a third of the speed: away from the hearth, and out of the thick clothes, until it is over."""
        s = self.state()
        hot = lambda s: re.search("hot|scorch|blaz", s.get("warmth") or "", re.I)
        if not hot(s) or self.away(s) or self.hostiles(s, 20) or self.hours(s) - self.trips.get("cooled", -99) < 1:
            return
        self.trips["cooled"] = self.hours(s)
        self.to_den()
        before, here = s["speed"], self.state()["pos"]
        with self.coat_off(self.THICK, f"@{here[0]},{here[1]}"):
            for _ in range(12):
                self.do("act pause 300")
                s = self.state()
                if not hot(s) or self.hostiles(s, 15):
                    break
        self.say(f"cooled off: speed {before} -> {self.state()['speed']}, {s.get('warmth') or 'comfortable'}")

    THICK = ("turnout coat", "turnout trousers", "flame-resistant hood", "flame-resistant gloves", "turnout boots",
             "full-face motorcycle helmet", "ballistic vest")

    @contextmanager
    def coat_off(self, names=("turnout coat", "flame-resistant hood", "flame-resistant gloves"), at=None):
        """Firefighter's clothes beside a fire halve the speed from heat; they come back on even if the cooking fails."""
        off, s = [], self.state()
        if self.hostiles(s, 20) or self.bars(s["stamina"]) < 2.5:  # no time to stand there half dressed
            names = ()
        try:
            for name in names:
                if self.ask(f"takeoff {name}").get("ok"):
                    off.append(name)
                self.close()
            yield
        finally:
            for name in off:
                if self.hostiles(self.state(), 8):  # hands first, sleeves later
                    self.arm()
                    self.fight(8)
                self.do(f"goto {at}") if at else self.at_base()
                if not self.activity(f"wear {name}"):
                    self.close()
                    self.do(f"goto {at}") if at else self.at_base()
                    if not (r := self.ask(f"wear {name}"))["ok"]:
                        self.say(f"NOT PUT BACK ON: {name}: {r.get('error') or r.get('menu')}"[:200])

    def sip(self, tile):
        """Thirst comes before the dough, which takes all the clean water there is."""
        for _ in range(4):
            if not re.search("thirst|dehydr|parched", self.state()["thirst"], re.I):
                return
            if not self.glasses(True) and self.glasses(False):
                self.boil(tile, 16)
            if not self.ask("eat clean water").get("ok"):
                self.close()
                return

    RAW_WATER = r"(?<!clean )(?<!soapy )(?<!salt )water\b(?! purif| faucet| heater)"

    def glasses(self, clean):
        """How many glasses of clean or else of raw water he can cook with: what stands in reach, and what he carries."""
        mine = [n for line in self.ask("inv water").get("inventory", []) for n in re.split(r", |: ", line)]
        found = [re.search(r"^(?:(\d+) x )?[^>]*> (?:([\d.]+) ?(m?)L )?(clean )?water(?: \([a-z ]+\))*$", n) for n in mine]
        return self.at_hand("clean water" if clean else self.RAW_WATER) + sum(
            int(m[1] or 1) * int(float(m[2] or .25) / (250 if m[3] else .25)) for m in found if m and bool(m[4]) == clean)

    def fire_watch(self, look):
        """Flames in the house outside the hearth: what to do about them is for whoever watches to say."""
        home = self.base_tile()
        if not home or "center" not in look or look["center"][2] != home[2]:
            return
        cx, cy, _z = look["center"]
        at = lambda f: (cx + f["dx"], cy + f["dy"])
        hearths = {at(f) for f in look.get("features", []) if any(w in f["name"] for w in self.HEARTH)}
        fires = sorted({at(f) for f in look.get("features", []) if re.search(r"DANGER: (small |raging )?fire$", f["name"])
                        and max(abs(at(f)[0] - home[0]), abs(at(f)[1] - home[1])) <= 14} - hearths)
        now = self.hours(self.state())
        if not fires or 0 <= now - self.fire_asked < .05:
            return
        self.fire_asked = now
        if self.handback("fire at home", f"{len(fires)} tiles burn in or beside the house, outside the hearth: {fires[:8]}",
                         {"put_out": "fetch the extinguisher and spray, the nearest flame first",
                          "leave": "carry on, it is no danger"}, self.describe(self.state(), []), "put_out")[0] == "put_out":
            self.douse(hearths)

    def douse(self, hearths):
        """Spray what burns near by, from the next tile; stops when hurt, when it is out, or when the spray is."""
        weight = {"DANGER: small fire": 1, "DANGER: fire": 2, "DANGER: raging fire": 3}
        self.dousing = True
        try:
            x, y, _z = self.state()["pos"]
            if "small fire extinguisher" not in str(self.ask("inv extinguisher").get("inventory")):
                self.at_base()
                self.ask("take small fire extinguisher")
                self.activity("state")
                self.ask(f"goto @{x},{y}")
            for _ in range(20):
                look = self.ask("look 9")
                cx, cy, _z = look["center"]
                fires = {(f["dx"], f["dy"]): weight[f["name"]] for f in look["features"] if f["name"] in weight
                         and (cx + f["dx"], cy + f["dy"]) not in hearths}
                if not fires:
                    self.say("the fire is out")
                    return True
                if self.worst_hp(self.state()) < 3:
                    break
                if near := [k for k in fires if k in self.STEPS]:
                    r = self.ask("use small fire extinguisher")
                    if r.get("category") != "DIRECTION":
                        break
                    self.ask("act " + self.STEPS[max(near, key=fires.get)])
                    continue
                for dx, dy in sorted(fires, key=lambda k: max(map(abs, k))):
                    self.ask(f"goto {dx} {dy} 1")
                    if self.state()["pos"][:2] != [cx, cy]:
                        break
                else:
                    break
            self.say("the fire still burns")
            return False
        finally:
            self.dousing = False

    def boil(self, tile, portions):
        if not self.glasses(False):
            raise Stop("no raw water to boil")  # before any wood is burned for it
        self.light(tile, 4)
        for some in (*range(portions, 1, -2), 1):  # as much as there is
            self.boiling = True  # nobody drinks out of a pond while the clean water is on the fire
            try:
                return self.make(f"{some} clean water")
            except Stop as e:
                if some <= 1 or "missing" not in str(e):
                    raise
            finally:
                self.boiling = False

    def purify(self):
        """Without a hearth: tablets or bleach make the raw water at the store clean, a litre at a time."""
        if self.glasses(False) < 4:
            raise Stop("nothing beside the store that holds a fire")
        before, first = self.glasses(True), self.glasses(False)
        while (raw := self.glasses(False)) >= 4:
            self.boiling = True
            try:
                self.make("1 clean water")
            except Stop as e:
                if "missing" in str(e) and self.glasses(True) == before:
                    raise Stop("nothing beside the store that holds a fire, and nothing that purifies water") from e
                if "missing" not in str(e):
                    raise
                break
            finally:
                self.boiling = False
            if self.glasses(False) >= raw:
                break
        self.arm()
        self.say(f"purified water: {first - self.glasses(False):g} glasses")  # counted raw: he drinks of the clean while he works

    def butcher(self):
        """Cut up the fresh game that lies beside the store, or was brought along."""
        done = 0
        with self.lamp_at_home():
            self.at_base()
            self.ask("drop corpse of a")
            for _ in range(6):
                look = self.ask("look 1 corpse of a")
                names = [(n, i) for i in look["items"] for n in i["names"] for n in n.split(", ")
                         if re.search("corpse of a " + self.PREY[1:], n) and "rotten" not in n]
                if not names:
                    break
                name = re.search("corpse of an? ([a-z ]+)", names[0][0])[1].strip()
                x, y, _z = look["center"]
                self.do(f"goto @{x + names[0][1]['dx']},{y + names[0][1]['dy']}")
                self.ask("act butcher")
                self.ask(f"pick {name}")
                r = self.ask("pick Full butchery")
                if not r["ok"]:
                    self.close()
                    break
                self.activity("state")
                done += 1
                self.at_base()
        self.say(f"butchered {done}")

    def crack_nuts(self):
        """Nuts in the shell feed nobody: twenty at a time are cracked on a large rock."""
        self.trips["anvil"] = bool(self.at_hand("large rock"))
        while (n := self.at_hand(self.NUTS)) >= 20 and self.at_hand("large rock"):
            try:
                self.make("Handful of shelled hickory nuts")
            except Stop as e:
                self.say(str(e))
                break
            if self.at_hand(self.NUTS) >= n:
                break

    def rock_wanted(self):
        """An anvil for the nuts: one large rock, if none lies at home or is carried."""
        base = self.base_tile()
        return bool(base) and not self.trips.get("anvil") and self.hours(self.state()) - self.trips.get("no_rock", -99) > 72 and not any("large rock" in str(names) for at, names in self.seen.items()
                                      if max(abs(a - b) for a, b in zip(map(int, at.split(",")), base)) <= 2) and \
            "large rock" not in str(self.ask("inv large rock").get("inventory"))

    def kitchen(self):
        """Butcher and cook when it pays: fresh meat at once, what keeps only when food or clean water runs short."""
        self.clear_larders()
        self.from_fire()  # what a fight made him leave there
        self.home()
        self.at_base()
        self.note_items(self.do("look 3"))
        try:
            if self.at_hand("corpse of a " + self.PREY[1:]) or re.search("corpse of a " + self.PREY[1:], str(self.ask("inv"))):
                self.butcher()
            self.throw_out()
            self.crack_nuts()
            wet = self.glasses(True) + self.glasses(False)
            todo = [d for d in self.to_cook() if d[2] not in ("flatbread", "boiled noodles") or wet >= 2]
            lying = str(self.ask("look 1 in progress").get("items"))
            if any(f"in progress {d[1]}" in lying for d in self.DISHES) or any(own and (n >= 11 or dish != "flatbread") for n, _raw, dish, own in todo) or todo and self.food_left() < 4 or \
                    self.glasses(True) < 2 and self.glasses(False) >= 8 or self.trips.get("hearthless") and self.glasses(False) >= 4:
                self.cook()
        except Stop as e:
            self.say(f"kitchen: {e}")
            if "no wood" in str(e):  # the same question at once again would end the same way
                self.trips["cook_later"] = self.hours(self.state())
            self.close()
            self.arm()

    def stash(self):
        self.home()
        self.torch = None
        self.flashlight(False)
        self.goggles(False)
        self.reload("flashlight (off")
        r = self.do("drop all but " + ", ".join(KIT + self.armoury() + [f"1 {w}" for w in [self.trips.get("spare")] if w]))
        self.say(r.get("note", r.get("error", "")))
        self.lighten()
        self.arm()

    # What the sky tells without a watch: from and to, in hours of the day.
    SKY = {"Around midnight": (23, 25), "Dead of night": (1, 4), "Around dawn": (4.5, 7), "Early morning": (5, 8),
           "Morning": (8, 11), "Around noon": (11, 13), "Afternoon": (13, 17), "Early evening": (17, 19),
           "Evening": (19, 21), "Around dusk": (18.5, 22)}

    def hours(self, s):
        """The game's clock, in hours. Without a watch it is the last time known for sure, or else the morning it all
        began, and what has gone by since, put right by the sky."""
        day = datetime.strptime(f"{s['date'].split(', ')[-1][:3]} {s['date'].split()[-1]} 2000", "%b %d %Y").timestamp() / 3600
        gone = s.get("since_start", 0) / 3600
        try:
            at = datetime.strptime(s["time"].replace(" ", ""), "%I:%M:%S%p")
            now = day + at.hour + at.minute / 60 + at.second / 3600
        except ValueError:
            now = self.trips.get("clock", day - (gone + 8) // 24 * 24 + 8) + gone
            low, high = self.SKY.get(s["time"], (0, 24))
            if s["time"] == "Around midnight" and now < day + 12:  # the new day has begun
                low, high = 0, 1
            now = min(max(now, day + low), day + high, day + 23.99)
        if "since_start" in s:
            self.trips["clock"] = now - gone
        return now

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

    PLANTS = r"cattail|lotus|underbrush$|blueberr|strawberr|blackberr|raspberr|huckleberr|cranberr|grape|apple tree|" \
             r"pear tree|cherry tree|peach tree|plum tree|apricot tree|mulberry|elderberr|hazelnut|walnut|chestnut|" \
             r"dandelion|burdock|chicory|sunflower|artichoke|wild|bird nest|squash|pumpkin|corn|potato|tomato|carrot|onion|garlic|" \
             r"asparagus|salsify"
    BARREN = r"harvested|dead|young|sapling|seedling|(?<!sun)flower|stump|wild ?life"

    def forage(self, where="", hours=3):
        """Pick what grows wild round here, or @p where in map tiles from here; cattails and lotus feed best."""
        start = self.state()
        self.pick_orders = None
        if where:
            dx, dy = (int(n) for n in where.split())
            self.go(f"{dx} {dy}")
        t0, picked, tried, heed, fights, hunts = self.hours(self.state()), 0, set(), 20, 0, 0
        known = len(self.sighted(t0))
        sated = False
        walked = [[p // 24 for p in self.state()["pos"][:2]]]
        self.full_bags, ate = False, -1
        while self.hours(self.state()) - t0 < float(hours):
            s = self.state()
            if self.hostiles(s, heed):
                if self.fight(heed) == "alone":  # behind a fence, or it has not seen us: pick on, and heed what comes nearer
                    heed = min((c["dist"] for c in self.hostiles(self.state())), default=heed + 1) - 1
                    if heed < 4:
                        self.say("something is watching from close by: enough picked here")
                        break
                    continue
                fights += 1
                here = [p // 24 for p in self.state()["pos"][:2]]
                known = len(self.sighted(t0))
                if where and (max(abs(a - b) for a, b in zip(here, walked[0])) > 2 or not self.picks_on(picked, fights, here)):
                    self.say("enough picked after that")
                    break
                continue
            if bad := self.unfit(s):
                self.say(f"enough picked, {bad}")
                break
            if where and len(afar := self.sighted(t0)) > known:  # seen from here, but not met yet: go on, or not
                known = len(afar)
                if not self.picks_on(picked, fights, [p // 24 for p in s["pos"][:2]], afar):
                    self.say("home before they come")
                    break
                continue
            if picked and re.search("hungry|famish|starv", s["hunger"], re.I) and self.hours(s) - ate > .5:
                ate, had = self.hours(s), []
                while len(had) < 12 and not re.search("satisf|full|engorged", self.state()["hunger"], re.I) and \
                        not self.hostiles(self.state(), 30) and (got := self.consume(False)):
                    had.append(got)
                self.say("ate on the way: " + (", ".join(had) or "nothing at hand"))
                self.full_bags = self.full_bags and not had
                continue
            load = int(re.sub(r"\D", "", str(s.get("carry", ""))) or 0)
            if where and (self.full_bags or load >= 115):  # with more he is out of breath at every step, and nobody is outrun
                self.say("the bags are full: home with it" if self.full_bags else f"a load of {load}% of what can be carried well: home with it")
                break
            if where and hunts < 2 and any(re.search(self.FOWL, c["name"]) and c["dist"] <= 25 and not c.get("dz") for c in s.get("creatures", [])):
                hunts += 1
                self.hunt_birds(20)
                continue
            look = self.do("look 45")
            cx, cy, _z = look["center"]
            if where and not sated and self.berries() >= self.MOST_BERRIES:
                sated = True
                self.say("berries enough for two days: only what keeps from here on")
            spoils = lambda name: sated and re.search(self.BERRY, name, re.I)
            near = sorted(((max(abs(f["dx"]), abs(f["dy"])) - self.plant_worth(f["name"]), f)
                           for f in look["features"] if re.search(self.PLANTS, f["name"], re.I) and
                           not re.search(self.BARREN, f["name"], re.I) and not spoils(f["name"]) and
                           (cx + f["dx"], cy + f["dy"]) not in tried),
                          key=lambda a: a[0])
            lying = [(x, y, good) for i in look["items"] if max(abs(i["dx"]), abs(i["dy"])) <= 24 and
                     (x := cx + i["dx"], y := cy + i["dy"]) not in tried and (good := self.food_among(i["names"]))]
            for x, y, name in self.passed_by([cx, cy, _z], tried) if where else []:
                if re.search(self.PLANTS, name, re.I) and not re.search(self.BARREN, name, re.I) and not spoils(name):
                    near.append((max(abs(x - cx), abs(y - cy)) - self.plant_worth(name), {"dx": x - cx, "dy": y - cy, "name": name}))
                elif (x, y) not in [lot[:2] for lot in lying] and (good := self.food_among([name])):
                    lying.append((x, y, good))
            # one nut after another led ten map tiles off, into a pack from the shops
            strays = lambda x, y: bool(where) and max(abs(x // 24 - walked[0][0]), abs(y // 24 - walked[0][1])) > self.LEASH
            near = sorted((n for n in near if not strays(cx + n[1]["dx"], cy + n[1]["dy"])), key=lambda a: a[0])
            lying = [lot for lot in lying if not strays(*lot[:2])]
            if where and not lying and (rocks := [(x, y) for i in look["items"] if "large rock" in str(i["names"]) and
                                                  max(abs(i["dx"]), abs(i["dy"])) <= 24 and
                                                  (x := cx + i["dx"], y := cy + i["dy"]) not in tried]) and self.rock_wanted():
                at = min(rocks, key=lambda a: max(abs(a[0] - cx), abs(a[1] - cy)))
                tried.add(at)
                self.say("a large rock to crack nuts on")
                full = self.full_bags
                self.gather([(*at, ["large rock"])])
                if self.rock_wanted():  # six litres fit in no small bag, which is not full for that
                    self.full_bags = full
                    self.trips["no_rock"] = self.hours(s)
                continue
            if lying and where:  # dropped there before, or fallen from a tree
                tried.update(lot[:2] for lot in lying)
                self.say("food lies there: " + ", ".join(n for lot in lying for n in lot[2])[:200])
                self.gather(sorted(lying, key=lambda a: max(abs(a[0] - s["pos"][0]), abs(a[1] - s["pos"][1]))))
                continue
            if not near:
                if not where or self.dark(s, -1) or not (on := self.next_wood(walked)) or not self.picks_on(picked, fights, on):
                    break
                walked.append(on)
                self.trips.setdefault("foraged", {})[f"{on[0]},{on[1]}"] = self.hours(s)
                here = [p // 24 for p in s["pos"][:2]]
                self.go(f"{on[0] - here[0]} {on[1] - here[1]}")
                continue
            plant = near[0][1]
            at = cx + plant["dx"], cy + plant["dy"]
            tried.add(at)
            if not self.do(f"goto @{at[0]},{at[1]} 1")["ok"]:
                continue
            if max(abs(a - b) for a, b in zip(self.state()["pos"], at)) > 1:
                continue
            picked += self.pick_plant(at)
        self.say(f"picked {picked} plants" if tried else "nothing to pick in sight")
        return picked

    LEASH = 4  # map tiles from where the picking began

    def sighted(self, since):
        """Enemies noted since then, as (name, map tile)."""
        return [(h[4], h[:2]) for h in self.trips["hazards"] if h[3] >= since]

    BERRY = r"(?:straw|black|rasp|huckle|blue|mul|elder|goose|cran)berr|mayapple"
    MOST_BERRIES = 50  # they keep for two days and a half: no more than is eaten by then

    def berries(self):
        """Handfuls of berries not yet rotten, those carried and those last seen at home."""
        base = self.base_tile() or [-999, -999, 0]
        home = [n for at, names in self.seen.items() for n in names
                if max(abs(a - b) for a, b in zip(map(int, at.split(",")), base)) <= 1]
        mine = [n for line in self.ask("inv").get("inventory", []) for n in re.split(r", |: ", line)]
        return sum(int(m[1] or 1) for n in home + mine if "rotten" not in n and " > " not in n
                   and (m := re.match(rf"(?:(\d+) x )?(?:cooked |handfuls? of )?{self.BERRY}", n.strip())))

    def throw_out(self):
        """What is rotten goes to the front door: beside good food the game cooks with it."""
        home = self.base_tile()
        bad = [n for i in self.ask("look 1 (rotten)").get("items", []) for n in i["names"]]
        count = sum(int((re.match(r"(\d+) x ", n) or [0, 1])[1]) for n in bad)
        if count >= 10 and self.post_file.exists() and not self.hostiles(self.state(), 20):
            post = json.loads(self.post_file.read_text())
            self.haul(f"@{home[0]},{home[1]}", f"@{post[0]},{post[1]}", "(rotten)")
            self.at_base()

    @staticmethod
    def plant_worth(name):
        """How many steps further a plant is worth walking: a berry bush always gives a meal, searched underbrush one time in ten."""
        return -2 if "underbrush" in name else 0 if re.search("dandelion|burdock|chicory", name) else 12

    def passed_by(self, here, tried, most=60):
        """What there was to eat along the way, seen in walking; what lies at home is no find."""
        base = self.base_tile() or [-999, -999, 0]
        for at in [a for a in self.noticed if a[:2] in tried]:
            del self.noticed[at]
        return [(x, y, name) for (x, y, z), name in self.noticed.items()
                if z == here[2] and max(abs(x - here[0]), abs(y - here[1])) <= most and
                max(abs(x - base[0]), abs(y - base[1])) > 24 and not self.avoided(x // 24, y // 24)]

    def picks_on(self, picked, fights, on, afar=()):
        """Whether to go on looking for wild food at that map tile or to take home what he has: for the decider."""
        s = self.state()
        # the first light of the morning has the whole day after it
        dark, way = not 4 <= self.clock(s) <= 19.5, self.way_facts(*on)
        # "on x3" holds for three woods, as long as nothing but the wood is another one
        here = [p // 24 for p in s["pos"][:2]]
        seen = ", ".join(f"{name} {max(abs(a - b) for a, b in zip(at, here))} map tiles away" for name, at in afar)
        as_before = [fights, len(self.sighted(self.hours(s) - 1)), self.worst_hp(s), bool(dark), bool(way) and "nothing dangerous is known" in way]
        if self.pick_orders and self.pick_orders[1] == as_before and self.pick_orders[0] > 0:
            self.pick_orders[0] -= 1
            return True
        self.again = 1
        back = max(abs(p // 24 - b // 24) for p, b in zip(s["pos"][:2], self.base_tile() or s["pos"]))
        go_on = self.judge(
            "pick_on", f"Out for wild food, {picked} plants picked so far, {fights} fights on this trip. {s['time']}. "
            f"Head or torso at {self.worst_hp(s)} of 5, breath {self.bars(s['stamina'])} of 5, {s.get('pain') or 'no pain'}. " +
            (f"JUST SEEN from here, they have not come yet: {seen}. " if seen else "") +
            f"At home {self.trips.get('portions', 0)} portions of food, {self.eaten()} are eaten a day; body weight: "
            f"{s.get('weight_feeling') or 'normal'}. {'It gets dark' if dark else 'Hours of daylight are left'}; crossing one more wood takes "
            f"a minute, picking a plant a few; home is {back} map tiles or some {back * .6 + 1:.0f} minutes away. "
            f"The next wood: {way or 'no way there is known'}.",
            "Go on looking for wild food in the next wood, or go home with what there is? One wood in two or three has something; "
            "every further wood is further from help.",
            {"on": "walk on to the next wood", "home": "go home now"}, "home" if fights or seen or not picked else "on") == "on"
        self.pick_orders = [self.again - 1, as_before] if go_on else None
        return go_on

    def next_wood(self, walked, most=12):
        """The forest tile next to here that he has not been on, for walking on through a wood; None at its end."""
        x, y = (p // 24 for p in self.state()["pos"][:2])
        rows = self.do("overmap 2")["overmap"]
        mid = len(rows) // 2
        woods = [[x + cx - mid, y + cy - mid] for cy, row in enumerate(rows) for cx, c in enumerate(row) if c == "F"]
        now = self.hours(self.state())
        woods = [w for w in woods if w not in walked and not self.avoided(*w) and not self.bare(*w, now) and
                 max(abs(w[0] - walked[0][0]), abs(w[1] - walked[0][1])) <= self.LEASH]  # not ever further into the wild
        return min(woods, key=lambda w: abs(w[0] - x) + abs(w[1] - y), default=None) if len(walked) < most else None

    REGROWS = 240  # hours

    def bare(self, x, y, now):
        """Was that map tile picked over not long ago?"""
        return now - self.trips.setdefault("foraged", {}).get(f"{x},{y}", -999) < self.REGROWS

    def bare_beside(self, x, y, now):
        """How many of the eight map tiles round it were picked over: one sees some way into the next wood."""
        return sum(self.bare(x + dx, y + dy, now) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)

    ROAMER = r"amalgamation|wasp|dog|wolf|runner|hunter"  # fast: met two map tiles further on the next day

    @staticmethod
    def ago(hours):
        hours = max(0, hours)
        return f"{hours / 24:.0f} days ago" if hours >= 36 else f"{hours:.0f} hours ago" if hours >= 2 else f"{hours * 60:.0f} minutes ago"

    def hazard_text(self, h, now):
        return (f"{'the survivor died there' if h[4] == 'died here' else h[4]} {self.ago(now - h[3])} ({h[2] / 4.5:.1f} times our strength "
                f"then, {'it roams far and outruns everyone' if re.search(self.ROAMER, h[4]) else 'perhaps gone since'})")

    def way_facts(self, x, y, here=None):
        """What is known about that map tile and the way there, in words; None when no way is known."""
        now, home = self.hours(self.state()), [p // 24 for p in (self.base_tile() or self.state()["pos"])[:2]]
        here = here or [p // 24 for p in self.state()["pos"][:2]]
        target = f"route {x - here[0]} {y - here[1]}"
        route, around = self.do(target).get("route", []), True
        if not route and [x, y] != here:
            route, around = self.do(target + " anyway").get("route", []), False
            if not route:
                return None
        bad = sorted(((self.left(h, now), h) for h in self.trips["hazards"]
                      if min([max(abs(h[0] - here[0] - wx), abs(h[1] - here[1] - wy)) for wx, wy in route] or [9]) <=
                      (2 if re.search(self.ROAMER, h[4]) else 1)),
                     key=lambda a: -a[0])
        bad = [(n, h) for n, h in bad if n >= .5 and h[:2] != home]  # what was at home is the same for every way
        bad = list({h[4]: (n, h) for n, h in reversed(bad)}.values())[::-1]  # one that walked along is told of once
        text = f"{max(abs(x - home[0]), abs(y - home[1]))} map tiles from home, {len(route)} to walk; "
        text += ("beside the way were met: " + ", ".join(self.hazard_text(h, now) for n, h in bad[:3]) +
            (f" and {len(bad) - 3} more" if len(bad) > 3 else "")) if bad else "nothing dangerous is known on the way"
        if route:
            died, town = self.deaths(here, route), self.town(here, route)
            text += (f"; died {died} times near this way before" if died else "") + \
                (f"; {town:.0%} of the way leads through streets, where crowds of the dead stand" if town >= .2 else "")
        said = self.trips.setdefault("said", {}).get(f"{x},{y}")
        tries = self.trips.get("tries", {}).get(f"{x},{y}", 0)
        text += "" if around else "; no way around the places marked as dangerous is known"
        return text + (f"; turned back before it {tries} times" if tries else "") + \
            (f"; the watcher calls it {said[0]}{': ' + said[1] if said[1] else ''}" if said else self.near_avoided(x, y, here, route))

    def near_avoided(self, x, y, here, route):
        """A crowd at the next door is as near as one at the target itself."""
        for at, (word, why) in self.trips.get("said", {}).items():
            a = tuple(map(int, at.split(",")))
            if word == "avoid" and min(max(abs(a[0] - wx), abs(a[1] - wy)) for wx, wy in
                                       [(x, y), *((here[0] + dx, here[1] + dy) for dx, dy in route)]) <= 1:
                return f"; a place next to {'it' if max(abs(a[0] - x), abs(a[1] - y)) <= 1 else 'the way'} is to be avoided: {why}"
        return ""

    def avoided(self, x, y):
        return self.trips.setdefault("said", {}).get(f"{x},{y}", [""])[0] == "avoid"

    def wild_places(self):
        """Where something to eat may grow, as (facts, what to call), the nearest and quietest first: by distance alone it was
        the gardens of the town again and again, where he died, and not the woods on the other side of the house."""
        self.mark()
        here = [p // 24 for p in self.state()["pos"][:2]]
        now = self.hours(self.state())
        r = self.do("overmap 15")
        self.built = self.built or [(here[0] + dx, here[1] + dy) for name, dx, dy in r["places"] if first_match(PLACES, name, 3)]
        found = [(name, dx, dy) for name, dx, dy in r["places"]
                 if re.search(r"\bpond|spring|swamp|lake shore|river bank|farm|garden", name)]
        rows = r["overmap"]
        mid = len(rows) // 2
        # what was picked bare is left out before the thinning, or the fresh wood next to it is never offered
        woods = [(x - mid, y - mid) for y, row in enumerate(rows) for x, c in enumerate(row) if c == "F" and
                 not self.bare(here[0] + x - mid, here[1] + y - mid, now)]
        # the edge of the wood is enough, and one of every three tiles to choose from
        for dx, dy in sorted(woods, key=lambda a: max(map(abs, a))):
            if all(max(abs(dx - a), abs(dy - b)) >= 3 for n, a, b in found if n == "forest"):
                found.append(("forest", dx, dy))
        out = []
        open_to = []
        for name, dx, dy in found:
            x, y = here[0] + dx, here[1] + dy
            if self.bare(x, y, now) or self.avoided(x, y):
                continue
            if route := self.do(f"route {dx} {dy}").get("route", []):
                risk = self.met(here, route, now) / 9 + self.deaths(here, route) / 3 + self.town(here, route) / 2
                open_to.append(((3 + len(route)) * (1 + risk) * (1 + self.bare_beside(x, y, now) / 4), name, x, y))
        for _, name, x, y in sorted(open_to):
            if len(out) >= 4:
                break
            if facts := self.way_facts(x, y, here):
                if beside := self.bare_beside(x, y, now):
                    facts += f"; {beside} of the 8 map tiles round it were picked over in the last ten days, so little may be left"
                out.append((f"pick wild food at the {name}, {facts}", lambda x=x, y=y: self.forage_at(x, y)))
        return out

    def forage_at(self, x, y):
        here = [p // 24 for p in self.state()["pos"][:2]]
        self.trips["foraged"][f"{x},{y}"] = self.hours(self.state())
        self.bring_rocks()
        self.trips_file.write_text(json.dumps(self.trips))
        self.keep_save()
        try:
            self.wear_bag()
            self.chosen = True
            self.forage(f"{x - here[0]} {y - here[1]}")
        except Died:
            raise
        except Stop as why:
            self.say(f"cut short: {why}")
        finally:
            self.chosen = False
        self.stash()
        self.note_items(self.do("look 4"))

    EATABLE = re.compile("|".join(map(re.escape, FOOD)) + r"|tortilla|potato|flour|\bclam|rice\b|pasta|macaroni|spaghetti", re.I)

    def food_among(self, names):
        gum = any("chewing gum" in n for n in names)  # its flavours are listed like fruit
        return [n for n in names if (self.EATABLE.search(re.sub(r"^.*> ", "", n)) or edible(n)) and not (gum and "(cold)" in n) and
                not re.search(r"rotten|dirty|poor fit|knife|filthy|board|pills|empty|\bgum\b|\+\+|\||Bruised|masher|grater|"
                              r"Wheel|cookbook|lotus flower|food organ", n)]

    def clear_larders(self):
        """Food in the fridge and the other rooms at home is carried to the store: only there it is counted and eaten."""
        base, now = self.base_tile(), self.hours(self.state())
        been, lots = self.trips.setdefault("larders", {}), []
        for at, names in self.seen.items():
            x, y, z = map(int, at.split(","))
            far = max(abs(x - base[0]), abs(y - base[1]))
            if (1 < far <= 14 if z == base[2] else far <= 24) and now - been.get(at, -999) > 48 and \
                    (good := self.food_among(names) or [n for n in names if re.search(r"> (?:[\d.]+ ?m?L )?clean water\b", n)]):
                lots.append((z, x, y, good))
                been[at] = now
        if not lots:
            return
        self.say("bringing food to the store: " + "; ".join(n for *_, g in lots for n in g)[:160])
        try:
            for z, x, y, good in sorted(lots, key=lambda a: a[0] != base[2]):  # the other floors last
                if self.to_floor([x, y, z]):
                    self.gather([(x, y, good)])
        except Died:
            raise
        except Stop as why:
            self.say(f"cut short: {why}")
        self.stash()

    def food_seen(self):
        """What can be eaten where it was seen and left, as (x, y, names), by map tile."""
        base, now = self.base_tile(), self.hours(self.state())
        been, spots = self.trips.setdefault("fetched", {}), {}
        for at, names in self.seen.items():
            x, y, z = map(int, at.split(","))
            good = self.food_among(names)
            far = max(abs(x - base[0]), abs(y - base[1]))
            if good and z == base[2] and 24 < far < 340 and now - been.get(f"{x // 24},{y // 24}", -999) > 72:
                spots.setdefault((x // 24, y // 24), []).append((x, y, good))
        return spots

    def food_beside(self):
        """Out there already: take the food seen and left within three map tiles too, where nothing bad is known."""
        here, now = [p // 24 for p in self.state()["pos"][:2]], self.hours(self.state())
        for (x, y), lots in sorted(self.food_seen().items(), key=lambda a: max(abs(a[0][0] - here[0]), abs(a[0][1] - here[1]))):
            if max(abs(x - here[0]), abs(y - here[1])) > 3 or self.avoided(x, y):
                continue
            route = self.do(f"route {x - here[0]} {y - here[1]}").get("route", [])
            if (not route and [x, y] != here) or self.met(here, route, now) >= .5 or self.unfit(self.state()):
                continue
            self.say(f"on the way: food seen at ({x - here[0]:+d},{y - here[1]:+d})")
            self.trips["fetched"][f"{x},{y}"] = now
            if [x, y] != here:
                self.go(f"{x - here[0]} {y - here[1]}")
            self.gather(lots)
            return

    def food_spots(self):
        """Where food was seen and left, as (facts, what to call), nearest first."""
        spots, out, home = self.food_seen(), [], [p // 24 for p in self.base_tile()[:2]]
        for (x, y), lots in sorted(spots.items(), key=lambda a: max(abs(a[0][0] - home[0]), abs(a[0][1] - home[1]))):
            if not self.avoided(x, y) and (facts := self.way_facts(x, y)):
                what = "; ".join(n for _, _, g in lots for n in g)[:160]
                out.append((f"fetch food seen there: {what}; {facts}", lambda x=x, y=y, lots=lots: self.fetch_from(x, y, lots)))
        return out

    def egg_rounds(self):
        """Where hens walked about in the last two days and nobody looked for eggs in the last twelve hours, as
        (facts, what to call): they lay every day, so this food grows back."""
        s = self.state()
        now, home, out = self.hours(s), [p // 24 for p in self.base_tile()[:2]], []
        if not 5 <= self.clock(s) <= 18:  # a round takes two hours, and nobody sees a bird, or what hunts him, in the dark
            return out
        been = self.trips.setdefault("egg_rounds", {})
        hens = [tuple(map(int, at.split(","))) for at, when in self.trips.get("hens", {}).items() if 0 <= now - when < 48]
        far = lambda a, b: max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        left = sorted((h for h in hens if far(h, home) <= 7 and not self.avoided(*h) and
                       not any(now - when < 12 and far(h, tuple(map(int, at.split(",")))) <= 1 for at, when in been.items())),
                      key=lambda h: far(h, home))
        while left and len(out) < 2:
            first = left[0]
            group = [h for h in left if far(h, first) <= 2]
            left = [h for h in left if h not in group]
            if facts := self.way_facts(*first):
                out.append((f"hunt birds with thrown rocks by day (one feeds for half a day) and gather eggs where {len(group)} patches of ground had hens on them, "
                            f"last {min(now - self.trips['hens'][f'{x},{y}'] for x, y in group):.0f} hours ago, {facts}",
                            lambda group=group: self.gather_eggs(group)))
        return out

    FOWL = r"^(chicken|domestic (duck|goose|turkey)|(wild )?turkey|goose|pheasant|ruffed grouse|grouse|rabbit|cottontail)"

    def rocks(self):
        """How many throwing rocks are carried."""
        return sum(int(n or 1) for n in re.findall(r"(?:(\d+) x |[:>,\"] ?)rock\b", json.dumps(self.ask("inv"))))

    def bring_rocks(self):
        """The rocks that lie at home come along: where the birds are, there may lie none."""
        for i in self.ask("look 9 rock").get("items", []):
            if self.rocks() < 7 and any(re.fullmatch(r"(\d+ x )?rock", n) for n in i["names"]) and \
                    self.ask(f"goto {i['dx']} {i['dy']}")["ok"]:
                self.ask("take rock")
                break

    def pick_rocks(self, near):
        """Take the rocks in sight so far off."""
        x, y = self.state()["pos"][:2]
        spots = [(x + i["dx"], y + i["dy"]) for i in self.ask(f"look {near} rock").get("items", [])
                 if any(re.fullmatch(r"(\d+ x )?rock", n) for n in i["names"])]
        for at in sorted(spots, key=lambda p: max(abs(p[0] - x), abs(p[1] - y))):
            if self.ask(f"goto @{at[0]},{at[1]}")["ok"]:
                self.ask("take rock")

    def practise(self, seconds=40):
        """Rocks thrown along a room at home train the arm up to skill 2, where they begin to hit birds."""
        end, thrown, drop, searched = time.time() + seconds, 0, None, set()
        weapon = self.plain(self.state()["wielding"])
        try:
            while time.time() < end:
                s = self.state()
                if self.hostiles(s, 20) or self.bars(s["stamina"]) < 3:
                    break
                x, y = s["pos"][:2]
                if self.plain(s["wielding"]) != "rock" and not (self.rocks() and self.wield("rock")):
                    self.pick_rocks(9)
                    if not self.rocks():  # a dark room shows only what lies next to you: look where they flew
                        if not drop or drop in searched or not self.ask(f"goto @{drop[0]},{drop[1]}")["ok"]:
                            break
                        searched.add(drop)
                    continue
                searched.clear()
                line = drop
                if not line or line == (x, y):  # the longest free line from here, along a row or a column
                    rx, ry = s["map_radius"]
                    free = self.spread(s, [(0, 0)])
                    far = []
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        n = 0
                        while n < 7 and (dx * (n + 1), dy * (n + 1)) in free:
                            n += 1
                        far.append((n, dx * n, dy * n))
                    n, dx, dy = max(far)
                    if n < 2:
                        break
                    line = drop = (x + dx, y + dy)
                if self.ask("act throw_wielded").get("category") != "TARGET":
                    self.close()
                    break
                for _ in range(abs(line[0] - x)):
                    self.ask("act RIGHT" if line[0] > x else "act LEFT")
                for _ in range(abs(line[1] - y)):
                    self.ask("act DOWN" if line[1] > y else "act UP")
                r = self.ask("act FIRE")
                if r.get("category") == "TARGET" or not r.get("ok"):
                    self.close()
                    break
                thrown += 1
            if drop and not self.hostiles(self.state(), 20):
                self.ask(f"goto @{drop[0]},{drop[1]}")
                self.pick_rocks(9)
        finally:
            if weapon not in ("nothing", "rock") and self.plain(self.ask("state").get("wielding", "")) != weapon and \
                    not self.wield(weapon):
                self.recover(weapon)
        self.say(f"practised throwing: {thrown} rocks")
        return thrown

    def hunt_birds(self, minutes=40):
        """Throw rocks at the birds in sight: they run from who comes within six tiles, but not from what is thrown
        from seven. One is worth a dozen eggs. The weapon lies at the feet only while rocks fly."""
        began, got, thrown = self.hours(self.state()), 0, 0
        weapon = self.state()["wielding"]
        armed = weapon not in ("nothing", "") and self.plain(weapon) != "rock"
        bare, why = self.plain(weapon), "long enough"
        try:
            for _ in range(40):
                s = self.state()
                if (self.hours(s) - began) * 60 > minutes:
                    break
                if why := "near: " + self.hostiles(s, 25)[0]["name"] if self.hostiles(s, 25) else self.unfit(s) or self.sore_abroad(s):
                    break
                why = "long enough"
                birds = sorted((c for c in s.get("creatures", []) if re.search(self.FOWL, c["name"]) and not c.get("dz")
                                and c["dist"] <= 45), key=lambda c: c["dist"])
                x, y = s["pos"][:2]
                if self.dark(s) or not birds:
                    why = "too dark" if self.dark(s) else "no birds in sight"
                    break
                if self.rocks() < 4:
                    spots = [(x + i["dx"], y + i["dy"]) for i in self.ask("look 25 rock").get("items", [])
                             if any(re.fullmatch(r"(\d+ x )?rock", n) for n in i["names"])]
                    at, had = (x, y), self.rocks()
                    for _ in range(min(7, len(spots))):
                        at = min(spots, key=lambda p: max(abs(p[0] - at[0]), abs(p[1] - at[1])))
                        spots.remove(at)
                        self.do(f"goto @{at[0]},{at[1]}")
                        if self.hostiles(self.state(), 25):
                            break
                        if self.ask("take rock")["ok"] and self.rocks() - had >= 7:
                            break
                    if self.rocks() <= had:
                        why = "no rocks"
                        break
                    continue
                c = birds[0]
                if c["dist"] > 8:
                    self.do(f"goto @{x + c['dx']},{y + c['dy']} 7")
                    if self.state()["pos"][:2] == [x, y]:
                        why = "no way to the birds"
                        break
                    continue
                for _ in range(10):  # from one spot, as long as there are rocks and the bird stays
                    s = self.state()
                    near = [d for d in s["creatures"] if re.search(self.FOWL, d["name"]) and not d.get("dz") and d["dist"] <= 10]
                    if not near or self.hostiles(s, 20) or not self.rocks() and self.plain(s["wielding"]) != "rock" or \
                            not self.wield("rock"):
                        break
                    r = self.ask("act throw_wielded")
                    if r.get("category") != "TARGET":
                        self.close()
                        break
                    r = self.ask("act FIRE")
                    thrown += 1
                    if dead := re.search(r"The ([a-z ]+) dies!", " ".join(r.get("messages", []))):
                        got += 1
                        self.say(f"killed a {dead[1]} with a rock")
                        break
                if armed:
                    self.wield(bare)
                x, y = self.state()["pos"][:2]
                for i in self.ask("look 20 corpse of a").get("items", []):
                    for n in i["names"]:
                        if re.search("corpse of a " + self.FOWL[1:], n) and "rotten" not in n:
                            self.do(f"goto @{x + i['dx']},{y + i['dy']}")
                            self.ask("take corpse of a")
        finally:
            if armed and self.plain(self.ask("state").get("wielding", "")) != bare and not self.wield(bare):
                self.recover(bare)
        self.say(f"hunted birds: {got} with {thrown} rocks, stopped: {why}")
        return got

    def gather_eggs(self, group):
        """Walk over those map tiles, pick up every egg in sight that is not rotten, and hunt the birds themselves."""
        got = 0
        self.keep_save()
        self.bring_rocks()
        self.chosen = True
        try:
            queue, began = list(group[:5]), self.hours(self.state())
            for _ in range(8):
                here = [p // 24 for p in self.state()["pos"][:2]]
                hens, been = (self.trips.setdefault(k, {}) for k in ("hens", "egg_rounds"))  # a question on the way reads them anew
                far = lambda at: max(abs(at[0] - here[0]), abs(at[1] - here[1]))
                fresh = [at for k, when in hens.items() if when >= began and been.get(k, 0) < began
                         for at in [tuple(map(int, k.split(",")))] if far(at) <= 2 and not self.avoided(*at)]
                if not fresh + queue:
                    break
                x, y = min(fresh or queue, key=far)  # birds wander: go where one was seen on this very walk
                queue = [at for at in queue if at != (x, y)]
                been[f"{x},{y}"] = self.hours(self.state())
                try:
                    if [x, y] != here:
                        self.go(f"{x - here[0]} {y - here[1]}")
                except Stop as why:
                    if "no known way" not in str(why):
                        raise
                    continue  # the other patches may be open
                tried = set()
                for _ in range(20):
                    look = self.ask("look 40 egg")
                    cx, cy = look["center"][:2]
                    eggs = [(max(abs(i["dx"]), abs(i["dy"])), cx + i["dx"], cy + i["dy"], n) for i in look["items"] for n in i["names"]
                            if re.search(r"\begg\b(?! carton)", n) and "rotten" not in n]
                    eggs = [e for e in eggs if e[1:3] not in tried]
                    if not eggs:
                        break
                    _far, ex, ey, name = min(eggs)
                    tried.add((ex, ey))
                    self.go(f"@{ex},{ey}")
                    self.gather([(ex, ey, [name])])
                    got += 1
                self.hunt_birds()
                if self.trips["hens"].get(f"{x},{y}", began) < began:
                    del self.trips["hens"][f"{x},{y}"]  # none there any more
        except Died:
            raise
        except Stop as why:
            self.say(f"cut short: {why}")
        finally:
            self.chosen = False
            self.trips_file.write_text(json.dumps(self.trips))
        self.say(f"eggs from {got} places")
        self.home()
        self.stash()

    FUEL = re.compile(r"(?:\|. |\\. |\|\\ )?(?:(\d+) x )?(splintered wood|small wood block|straight stick|plank)\b")

    def fuel(self, near, far=0):
        """Known wood on this floor between so many tiles from the store, as {(x, y): {kind: how many}}."""
        hx, hy, hz = self.base_tile()
        out = {}
        for at, names in self.seen.items():
            x, y, z = map(int, at.split(","))
            if z == hz and far <= max(abs(x - hx), abs(y - hy)) <= near:
                for n in names:
                    if (m := self.FUEL.match(n)) and "burnt" not in n:
                        lot = out.setdefault((x, y), {})
                        lot[m[2]] = lot.get(m[2], 0) + int(m[1] or 1)
        return out

    def fuel_count(self, lots):
        """How much that is to burn, a plank counts for three; a meal takes about five, an evening of cooking ten to twenty."""
        return sum(n * (3 if kind == "plank" else 1) for lot in lots.values() for kind, n in lot.items())

    def wood_rounds(self):
        """Where wood was seen lying, when little is left at home, as (facts, what to call)."""
        here = self.fuel_count(self.fuel(14))
        lots = {at: lot for at, lot in self.fuel(110, 15).items() if not self.avoided(at[0] // 24, at[1] // 24)}
        for x, y in self.trips.get("no_haul", []):  # planks that stuck there once, behind a window
            for at in [a for a in lots if max(abs(a[0] - x), abs(a[1] - y)) <= 2]:
                lots[at].pop("plank", None)
        lots = {at: lot for at, lot in lots.items() if lot}
        if here >= 20 or not lots:
            return []
        hx, hy = self.base_tile()[:2]
        far = lambda a, b: max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        def brings(group):
            """One walk brings what fits the bags and a dozen planks, dragged."""
            return min(40, sum(n for lot in group.values() for kind, n in lot.items() if kind != "plank")) + \
                3 * min(self.PLANKS, sum(lot.get("plank", 0) for lot in group.values()))

        best = lambda at: brings({a: lot for a, lot in lots.items() if far(a, at) <= 12}) / (40 + far(at, (hx, hy)))
        out = []
        while lots and len(out) < 2:
            mid = max(lots, key=best)
            group = {a: lot for a, lot in lots.items() if far(a, mid) <= 12}
            lots = {a: lot for a, lot in lots.items() if a not in group}
            if brings(group) >= 6 and (facts := self.way_facts(mid[0] // 24, mid[1] // 24)):
                out.append((f"fetch firewood: about {brings(group)} pieces can be brought from {far(mid, (hx, hy))} m away and only {here} are left in the "
                            f"house (without a fire no cooking and no boiled water), {facts}", lambda group=group: self.gather_wood(group)))
        return out

    PLANKS = 12  # as many are dragged at once

    def drag_planks(self, piles, home):
        """From the farthest pile to the nearest, each added to what already follows, then home; says how many came along."""
        far = lambda a, b: max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        z, got, at = self.state()["pos"][2], 0, None
        while piles and got < self.PLANKS:
            nearer = [p for p in piles if at is None or far(p, home) <= far(at, home) + 2]
            if not nearer:
                break
            goal = max(nearer, key=lambda p: far(p, home)) if at is None else min(nearer, key=lambda p: far(p, at))
            n = piles.pop(goal)
            if not self.undisturbed(f"goto @{goal[0]},{goal[1]}") or self.state()["pos"][:2] != list(goal):
                continue
            if self.ask("haul plank")["ok"]:
                got, at = got + n, goal
            self.seen.pop(f"{goal[0]},{goal[1]},{z}", None)
        if not got:
            return 0
        self.undisturbed(f"goto @{home[0]},{home[1]}")
        x, y = self.state()["pos"][:2]
        self.do("haul")
        self.note_items(self.do("look 12"))
        came = self.fuel(3).get(tuple(home[:2]), {}).get("plank", 0)
        came = came or far((x, y), home) <= 14
        if not came:
            self.trips.setdefault("no_haul", []).append([x, y])
        self.say(f"dragged {got} planks, " + ("they are home" if came else f"they stayed behind near @{x},{y}"))
        return got

    def gather_wood(self, group):
        """What fits the bags goes in; planks, which fit in none, are dragged home behind him."""
        self.keep_save()
        self.wear_bag()
        self.chosen, self.full_bags = True, False
        home = self.base_tile()
        try:
            left = {at: lot for at, lot in group.items() if set(lot) - {"plank"}}
            while left and not self.full_bags and int(re.sub(r"\D", "", str(self.state().get("carry", ""))) or 0) < 115:
                x, y = self.state()["pos"][:2]
                at = min(left, key=lambda a: max(abs(a[0] - x), abs(a[1] - y)))
                self.go(f"@{at[0]},{at[1]}")
                self.gather([(*at, [k for k in left.pop(at) if k != "plank"])])
                self.note_items(self.do("look 12"))
            stuck = self.trips.get("no_haul", [])
            planks = {at: n for at, lot in self.fuel(110, 15).items() if at in group and (n := lot.get("plank", 0))
                      and not any(max(abs(at[0] - x), abs(at[1] - y)) <= 2 for x, y in stuck)}
            if planks:
                self.drag_planks(planks, home)
        except Died:
            raise
        except Stop as why:
            self.say(f"cut short: {why}")
        finally:
            self.chosen = self.full_bags = False
        self.home()
        self.stash()
        self.note_items(self.do("look 12"))
        self.say(f"firewood in the house now: {self.fuel_count(self.fuel(14))}")

    def fetch_food(self):
        """The nearest of them."""
        if spots := self.food_spots():
            spots[0][1]()

    def way_into(self, x, y):
        """What he saw through a window has no known way to it: walk round, open or lever what is shut."""
        tried, ring = set(), [(x + a, y + b) for a, b in ((0, 9), (9, 0), (-9, 0), (0, -9))]
        for _ in range(12):
            s = self.state()
            if self.hostiles(s, 15):
                self.fight()
            if self.do(f"goto @{x},{y} 1")["ok"]:
                return True
            look = self.do("look 24")
            cx, cy = look["center"][:2]
            shut = {(cx + f["dx"], cy + f["dy"]): f["name"] for f in look["features"] if not f.get("dz") and
                    (self.WAY_IN.search(f["name"]) or re.search(r"\bdoor", f["name"]) and "open" not in f["name"])}
            # doors before windows, and the near ones first
            ways = sorted((("window" in n) * 4 + max(abs(a - x), abs(b - y)), (a, b), n) for (a, b), n in shut.items()
                          if (a, b) not in tried and max(abs(a - x), abs(b - y)) <= 12)
            if ways:
                _far, at, name = ways[0]
                tried.add(at)
                self.say(f"no known way to @{x},{y}: trying the {name} @{at[0]},{at[1]}")
                if not ("locked" not in name and "door" in name and self.do(f"goto @{at[0]},{at[1]}")["ok"]):
                    self.pry(at)
            elif ring:
                at = min(ring, key=lambda a: max(abs(a[0] - cx), abs(a[1] - cy)))
                ring.remove(at)
                self.do(f"goto @{at[0]},{at[1]} 3")
            else:
                break
        return False

    full_bags = False  # something did not fit any more

    def heed_room(self, r):
        if "fits in no bag" in r.get("error", "") or any("not picked up" in m for m in r.get("messages", [])):
            self.full_bags = True

    def gather(self, lots):
        """Take what was seen, as (x, y, names), on this map tile."""
        for x, y, good in lots:
            if not self.do(f"goto @{x},{y} 1")["ok"] and not self.way_into(x, y):  # next to it: a rack is not stood on
                self.go(f"@{x},{y}")
                self.do(f"goto @{x},{y} 1")
            names = [re.split(r" [(\[]", re.sub(r"^\d+ x |⁺", "", n.split(" > ")[0]))[0].strip() for n in good]
            r = self.do(f"take @{x},{y} " + ", ".join(names))
            self.heed_room(r)
            self.say("; ".join(m for m in r.get("messages", []) if "pick up" in m)[:200] or
                     f"nothing taken at @{x},{y}: {r.get('error') or 'nothing said why'}"[:200])
            self.seen.pop(f"{x},{y},{self.state()['pos'][2]}", None)

    def fetch_from(self, mx, my, lots):
        base, now, been = self.base_tile(), self.hours(self.state()), self.trips["fetched"]
        here = [p // 24 for p in self.state()["pos"][:2]]  # ways are counted from where he stands
        dx, dy = mx - here[0], my - here[1]
        been[f"{mx},{my}"] = now
        self.trips_file.write_text(json.dumps(self.trips))
        self.keep_save()
        self.chosen = True  # picked with all that is known of the way: old marks beside it no longer forbid it
        try:
            self.wear_bag()
            if dx or dy:
                self.go(f"{dx} {dy}")
            self.gather(lots)
        except Died:
            raise
        except Stop as why:
            self.say(f"cut short: {why}")
            tries = self.trips.setdefault("tries", {})
            tries[f"{mx},{my}"] = tries.get(f"{mx},{my}", 0) + 1
            been[f"{mx},{my}"] = now - 56 if tries[f"{mx},{my}"] < 3 else now  # again in 16 hours, or in three days
            if self.hours(self.state()) - now < .25:  # hardly out of the door: what stood there will have moved in an hour
                been[f"{mx},{my}"] = now - 71
            self.trips_file.write_text(json.dumps(self.trips))
        finally:
            self.chosen = False
        self.home()
        self.stash()
        self.note_items(self.do("look 4"))

    def pick_plant(self, at):
        """Harvest the plant on that tile, next to us, and take what it gave."""
        x, y = self.state()["pos"][:2]
        first = len(self.messages)
        r = self.ask("act examine")
        if "Examine terrain" in str(r.get("windows")) or r.get("category") == "DEFAULTMODE" and not r.get("messages"):
            r = self.ask(f"act {self.STEPS[at[0] - x, at[1] - y]}")
        for _ in range(4):
            if r.get("category") != "YESNO":
                break
            r = self.ask("act YES")
            self.messages += r.get("messages", [])
        self.close()
        got = [m for m in self.messages[first:] if re.search(r"You (found|harvest|forage|pick)|You didn", m)]
        look = self.do("look 1")
        food = [self.short(n) for i in look["items"] for n in i["names"]
                if re.search(r"cattail|lotus|berr|egg|mushroom|dandelion|burdock|acorn|nut\b|nuts\b|apple|pear|cherr|"
                             r"peach|plum|apricot|grape|wild veg|wild root|wild herb|garlic|onion|corn|potato|tomato|"
                             r"carrot|squash|pumpkin|chicory|sunflower|artichoke", n, re.I)]
        for name in dict.fromkeys(food):
            self.heed_room(self.do(f"take {name}"))
        return bool(got or food)

    def close(self):
        """Close whatever menus are open."""
        for _ in range(4):
            r = self.dismiss()
            if not r.get("ok"):  # some must be answered
                r = self.ask("pick 0")
            if r.get("category", "DEFAULTMODE") == "DEFAULTMODE":
                break

    def fill(self):
        """Fill every empty container from the water he stands in or next to. In the dark he would not find it."""
        lit = not self.torch and "dark" in str(self.ask("state").get("light")) and not self.goggles(True)
        if lit:
            self.flashlight(True)
        try:
            self.draw()
        finally:
            self.note_items(self.do("look 1"))  # an emptied toilet is not a known water any more
            if lit:
                self.flashlight(False)

    def draw(self):
        done, odd, drained = {}, False, False
        stood = self.state()["pos"]
        for _ in range(60):
            if self.hostiles(self.state(), 8):
                self.fight(10)
                if self.state()["pos"] != stood:  # that is not a dry source
                    self.say("driven off from the water")
                    break
            r = self.ask("act examine")
            if "Examine terrain" in str(r.get("windows")):  # which tile: his own
                r = self.ask("act pause")
            if "belongs to" in (r := self.theirs(r)).get("stopped", ""):
                raise Stop("no water to draw here: " + r["stopped"])
            menu = r.get("menu", {})
            if not menu and not done and not odd:  # once more, and for the notes what it said
                odd = True
                self.say(f"examining the water gave: {json.dumps(r)[:600]}")
                self.close()
                continue
            if "water" not in menu.get("title", "") or not any("Pour into" in str(e) for e in menu.get("entries", [])):
                self.close()
                if done:  # drawn to the last drop, or so it seems
                    drained = True
                    self.say("no more to draw: " + (menu.get("title") or " ".join(r.get("messages", [])[-2:]) or str(r.get("windows"))[:150]))
                    break
                raise Stop("no water to draw here: " + (menu.get("title") or " ".join(r.get("messages", [])[-2:]) or
                                                        str(r.get("windows") or r.get("error") or "nothing to examine")[:200]))
            r = self.ask("pick Pour into")
            into = re.search(r"(?:\d+ )?(\S.*?)\s\s+[\d.]+ L", " ".join(r.get("highlighted", [])))
            if r.get("category") != "INVENTORY" or not into:
                self.say("nothing to pour into: " + str(r.get("highlighted") or r.get("messages") or r.get("windows"))[:150])
                self.close()
                break
            r = self.ask("act CONFIRM")
            if r.get("category", "DEFAULTMODE") != "DEFAULTMODE":
                self.say("the pouring asks: " + str(r.get("windows") or r.get("menu"))[:200])
                self.close()
                break
            name = re.sub(r"(?<=[a-z])s$", "", into[1])
            done[name] = done.get(name, 0) + 1
        if done:
            self.trips.pop("dry_house", None)
            at = stood
            spots = self.trips.setdefault("water", [])
            if drained:  # a toilet or a tub: nothing flows in again
                spots[:] = [s for s in spots if s != at]
            elif at not in spots:
                spots.append(at)
        self.say("filled: " + (", ".join(f"{n} {name}" for name, n in done.items()) or "nothing"))

    EMPTIES = "empty gallon jug, 12 empty plastic bottle, 4 empty glass jar, 4 empty tupperware, 4 empty canteen, 4 empty waterskin, " \
        "4 empty glass bottle, 2 empty jerrycan, 4 empty clay jug"

    stock = None

    def litres(self, radius=0):
        """How much water stands at the store, or within @p radius of where he is. On the way: what stood there last."""
        if not radius:
            if self.stock is not None and self.away(self.state()):
                return self.stock
            self.home()
        names = [n for i in self.ask(f"look {radius or 1} water").get("items", []) for n in i["names"]]
        found = [re.search(r"^(?:(\d+) x )?.*> (?:([\d.]+) ?(m?)L )?(?:clean )?water\b(?! purif| faucet| heater)", n) for n in names]
        much = sum(int(m[1] or 1) * float(m[2] or .25) / (1000 if m[3] else 1) for m in found if m)
        if not radius:
            self.stock = much
        return much

    def water_left(self):
        """What stands at the store and what is in his own pockets, in litres."""
        mine = [n for line in self.ask("inv water").get("inventory", []) for n in re.split(r", |: ", line)]
        found = [re.search(r"^(?:(\d+) x )?[^>]*> (?:([\d.]+) ?(m?)L )?(?:clean )?water$", n) for n in mine]
        return self.litres() + sum(
            int(m[1] or 1) * float(m[2] or .25) / (1000 if m[3] else 1) for m in found if m)

    def vessel(self):
        """What is made to pour needs an empty bottle in hand's reach: he takes one along from the store."""
        home, pos = self.base_tile(), self.state()["pos"]
        if home and home[2] == pos[2] and max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) <= 25 and \
                self.undisturbed(f"goto @{home[0]},{home[1]}"):
            self.undisturbed("take 1 empty jar, 1 empty bottle", 1)

    def water_known(self):
        """A spring he drew from, or a toilet or a tub that he saw holding some."""
        return bool(self.trips.get("water")) or any(
            re.match(r"(?:\d+ x )?water \[[\d.]+ L\]", n) for at, names in self.seen.items()
            if not self.owned(*map(int, at.split(",")[:2])) for n in names)

    EMPTY = re.compile(r"^(?!.*very small)\W*(?:\d+ x )?(?:[\w. ]+ )?(?:gallon jug|plastic bottle|glass jar|canteen|tupperware|waterskin|glass bottle|jerrycan|clay jug)$")

    def empties(self):
        """The bottles and jugs at the store and on him that hold nothing: the game names no content behind those."""
        names = [n for i in self.ask("look 1").get("items", []) for n in i["names"]]
        names += [n for line in self.ask("inv").get("inventory", []) for n in re.split(r", |: ", line)]
        return [n for n in names if self.EMPTY.search(n.strip())]

    def water_low(self, least=3):
        """Fetch water while there is still some left: healing takes days, and all of them drink."""
        s = self.state()
        if self.hours(s) - self.trips.get("water_waits", -99) < (1 if s["thirst"] else 5) and not re.search("dehydr|parched", s["thirst"], re.I):
            return  # it was thought over not long ago
        if self.water_known() and (much := self.water_left()) < least:
            self.say(f"only {much:.1f} L of water left")
            if not self.away(self.state()) and not self.empties():
                self.say("but every bottle is full: more of them are wanted")
                self.trips["water_waits"] = self.hours(s)
                return
            self.water()

    settled = False  # whether it was already decided that he goes for water now

    def water(self, settled=False):
        """With all empty jugs and bottles to one of the known waters, and home again."""
        self.chosen, self.settled = True, settled
        self.desperate = bool(re.search("dehydr|parched", self.state()["thirst"], re.I)) and self.water_left() < .25
        try:
            self.fetch_water()
        finally:
            self.desperate = self.chosen = self.settled = False

    def fetch_water(self):
        if not self.away(self.state()):  # else he is on the way already, with the jugs
            self.home()
            with self.lamp_at_home():
                self.big_bag()
                self.undisturbed("take " + self.EMPTIES)
        hx, hy, hz = self.base_tile()
        spots = [(10, *at) for at in self.trips.get("water", [])]  # a spring, for all that is known
        for at, names in self.seen.items():
            litres = [re.match(r"(?:\d+ x )?water \[([\d.]+) L\]", n) for n in names]  # in a toilet or a tub
            spots += [(float(m[1]), *map(int, at.split(","))) for m in litres if m]
        now, failed = self.hours(self.state()), self.trips.setdefault("no_water", {})
        home = (hx // 24, hy // 24)
        risk = {(x, y): self.met(home, [(x // 24 - home[0], y // 24 - home[1])], now) for _much, x, y, _z in spots}
        stock = self.water_left()  # counted here: counting means walking to the store
        for tried in range(4):
            left = sorted((-min(10, much) / (3 + max(abs(x - hx), abs(y - hy)) / 24) / (1 + risk[x, y] / 5), x, y)
                          for much, x, y, z in {s[1:]: s for s in spots}.values()  # the amount seen there, if one was
                          if z in (0, hz) and not self.avoided(x // 24, y // 24) and not self.owned(x, y)
                          and not 0 <= now - failed.get(f"{x},{y}", -99) <= (2 if self.desperate else 24))
            if not left:
                if tried:
                    break
                raise Stop("no water known, look at toilets, tubs and streams with `search`")
            ponds = {}  # two tiles of one pond are one choice
            for one in left:
                ponds.setdefault((one[1] // 24, one[2] // 24), one)
            left = list(ponds.values())
            facts = {(x, y): (f"{min(10, much):.0f} L or more in this very house, a minute's work without going outside" if (x // 24, y // 24) == home else
                              f"{min(10, much):.0f} L or more at map tile {x // 24 - home[0]:+d},{y // 24 - home[1]:+d}, {way}") for (_s, x, y) in left[:6]
                     for much, a, b, _z in spots if (a, b) == (x, y) and (way := self.way_facts(x // 24, y // 24))}
            names = {f"water_{i + 1}": at for i, at in enumerate(facts)}
            state = self.state()
            wait = (f"go home, and wait with it: {stock:.1f} L are left there and about 2 L are drunk a day" if tried else
                    f"wait with it, {stock:.1f} L of clean water are left, {self.glasses(False) / 4:.1f} L of raw water "
                    "wait to be boiled, and about 2 L are drunk a day")
            near = next((k for k, (x, y) in names.items() if (x // 24, y // 24) == home), None)  # no trip, nothing to weigh up
            first = near or self.judge("water", self.house(state), "Where should the survivor fetch water now?" +
                               (" The last place gave none, and the survivor is still out there." if tried else ""),
                               {k: "fetch water there: " + facts[at] for k, at in names.items()} | ({} if self.settled and not tried else {"wait": wait}),
                               "water_1" if self.desperate or stock < 1 and not tried else "wait", up=True) if names else "wait"
            if first not in names:
                self.say("the water waits")
                self.trips["water_waits"] = now
                break
            x, y = names[first]
            why = self.unfit(state)
            if why and (max(abs(x - hx), abs(y - hy)) > 100 or "storm" in why) and not re.search("parched|dehydr", state["thirst"], re.I):
                if tried:
                    break
                raise Stop(f"{why}: the water must wait")
            self.say(f"to the water @{x},{y}")
            try:
                if not tried:
                    self.keep_save()
                here = state["pos"]
                far = (x // 24 - here[0] // 24, y // 24 - here[1] // 24)
                if far != (0, 0):
                    self.go(f"{far[0]} {far[1]}")
                self.walk_to([x, y, next(z for _much, a, b, z in spots if (a, b) == (x, y))])
                self.fill()
                if lots := self.food_seen().get((x // 24, y // 24)):  # the food seen there comes along
                    self.gather(lots)
                break
            except Died:
                raise
            except Stop as why:
                self.say(f"cut short: {why}")
                chased = self.hostiles(self.state(), 20)
                failed[f"{x},{y}"] = now  # the next best place, unless something is after him
                self.trips_file.write_text(json.dumps(self.trips))
                if chased:
                    break
        self.stash()
        if self.bagged:  # it hinders in a fight, and is worn for the water alone
            self.undisturbed("takeoff duffel bag")
            self.bagged = False
        self.to_den()
        self.needs()

    bagged = False

    def big_bag(self):
        """Put on a duffel bag from the store for the empty jugs: no pocket holds more than one of them."""
        names = [n for i in self.ask("look 1").get("items", []) for n in i["names"]]
        jugs = sum(int(m[1] or 1) for n in names if (m := re.match(r"(?:(\d+) x )?gallon jug$", n)))
        if jugs > 1 and any(re.search(r"duffel bag$", n) for n in names):
            self.bagged = bool(self.undisturbed("wear duffel bag"))
        if not self.bagged:  # bottles do not fit into a jumpsuit either
            self.wear_bag()

    def shut(self, x, y, name):
        """Shut the thing at that tile; answers why not, or nothing if it is shut."""
        r = self.ask(f"goto @{x},{y} 1")
        pos = r.get("pos") or self.state()["pos"]
        if tuple(pos[:2]) == (x, y):  # in the doorway itself: one step on, to the side where he lives
            s = self.state()
            inside = next((t for t in (self.den_tile(), self.base_tile()) if t and t[2] == pos[2] and t[:2] != [x, y] and
                           max(abs(t[0] - x), abs(t[1] - y)) <= 30), None)
            if not inside or not self.steps_to(s, inside, 1):
                return "no place to step aside"
            pos = self.state()["pos"]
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
        if any((lx + f["dx"], ly + f["dy"]) == (x, y) and name in f["name"] for f in look["features"]):
            return "still open"
        return ""

    def needs(self):
        self.meet_needs()  # without the lamp: every switch costs a charge, and in a basement it is dark at each meal

    def stalked(self, s):
        """Whether one of those that no door gives way to, but nobody outruns, was about in the last two hours."""
        now = self.hours(s)
        if any(re.search(self.SHUT_OUT, c["name"], re.I) for c in self.hostiles(s, 20)):
            self.trips["stalked"] = now
            self.trips_file.write_text(json.dumps(self.trips))
        if "portal storm" in s.get("weather", "").lower():
            return True
        return abs(now - self.trips.get("stalked", -99)) < (8 if self.dark(s) else 2)

    def in_den(self, s):
        den = self.den_tile()
        return bool(den) and den[2] == s["pos"][2] and max(abs(den[i] - s["pos"][i]) for i in (0, 1)) <= 1

    begged = -99  # when help was last asked for against thirst or hunger

    def meet_needs(self):
        failed, full = set(), set()
        self.visited = set()
        boiled = False
        s = self.state()
        if self.stalked(s) and not self.in_den(s) and not self.away(s):  # food and bandages can wait for a shut door
            self.to_den()
        self.treat()
        self.nurse()
        s = self.state()
        now = self.hours(s)
        if not self.in_den(s) or not self.stalked(s) and \
                re.search("thirst|dehydr|parched|hungry|famish|starv" + ("|peckish" if self.thin(s) else ""),
                          s["thirst"] + s["hunger"], re.I):
            self.at_base()
        home, pos = self.base_tile(), self.state()["pos"]
        near = home and home[2] == pos[2] and max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) <= 1
        if near and not 0 <= now - self.trips.get("vitamins", -99) < 20:  # out of tins alone comes scurvy
            for pill in ("multivitamin", "calcium tablet", "vitamin C"):
                if self.ask(f"eat {pill}").get("ok"):
                    self.trips["vitamins"] = now
                self.close()
            for _ in range(4):  # bitter, but what rations lack: a tenth of the day's lime and iron, a quarter of the vitamin C
                if not self.ask("eat dandelion").get("ok"):
                    self.close()
                    break
                self.trips["vitamins"] = now
        if near and not 0 <= now - self.trips.get("bandaged", -99) < 12 and not self.hostiles(s, 15):
            self.trips["bandaged"] = now  # made in peace: with a wound that bleeds it is too late to look for cloth
            self.bandages(6)
        for _ in range(12):
            s = self.state()
            if self.hostiles(s, 15) and self.fight() != "alone":
                continue
            wants = []
            if re.search("thirst|dehydr|parched", s["thirst"], re.I):
                wants.append((s["thirst"], DRINK))
            if re.search("hungry|famish|starv" + ("|peckish" if self.thin(s) else ""), s["hunger"], re.I):
                wants.append((s["hunger"], FOOD))
            if re.search(self.BAD_PAIN, s["pain"], re.I) and self.dose_due(s):
                wants.append((s["pain"], self.PILLS))
            wants = [w for w in wants if w[0] not in failed]
            if not wants:
                break
            why, options = wants[0]
            if options is DRINK and 0 <= now - self.trips.get("dry_house", -99) < 6 and self.water_left() < .2:
                failed.add(why)  # the kitchen was looked through and holds nothing to drink: no need to walk or ask
                continue
            if options is not self.PILLS:
                if self.in_den(s) and (had := self.consume(options is DRINK)):  # kept in here for a siege
                    self.say("had " + had)
                    continue
                if self.in_den(s) and self.stalked(s) and self.judge(
                        "hungry", self.house(s) + " Something quick that no door gives way to was seen near the house "
                        f"{self.hours(s) - self.trips.get('stalked', 0):.1f} hours ago; the bathroom can be locked, the "
                        "kitchen is 6 steps away inside the same locked house.", f"The survivor is: {why}. Go to the kitchen now?",
                        {"eat": "go to the kitchen for food and drink, and back", "wait": "stay locked in, and go later"},
                        "eat" if re.search("famish|starv|dehydr|parched", why, re.I) else "wait") == "wait":
                    self.say(f"{why}, but something quick is about: stays behind the door for now")
                    failed.add(why)
                    full.add(why)
                    continue
                if options is DRINK and near and not boiled and not self.boiling and not self.hostiles(s, 15) and \
                        not self.glasses(True) and self.glasses(False) >= 2:
                    boiled = True  # once a call: without wood or a pot it is drunk as it is
                    try:
                        self.cook()
                    except Died:
                        raise
                    except Stop as e:
                        self.say(f"not boiled: {e}")
                    continue
                had = self.consume(options is DRINK)
                if had:
                    self.say("had " + had)
                    continue
                if self.too_full:
                    self.say(f"{why}, but the stomach is full: later")
                    full.add(why)
                if self.too_full or not self.at_base():
                    failed.add(why)
                    if options is DRINK and not self.too_full:
                        self.trips["dry_house"] = now
                continue
            for what in options:
                first = len(self.messages)
                if self.activity(f"eat {what}", other="no") and \
                        re.search("You (eat|drink|consume|swallow|take|slurp|chew)", " ".join(self.messages[first:])):
                    self.say("had " + what)
                    self.dose_file.write_text(str(self.hours(s)))
                    break
                if self.too_full:  # forcing it down ends in vomiting: later, when the stomach has emptied
                    self.say(f"{why}, but the stomach is full: later")
                    failed.add(why)
                    full.add(why)
                    break
            else:
                if not self.at_store(options):
                    failed.add(why)
        news = failed - full - self.lacking
        self.lacking |= failed - full
        if news:
            self.say("nothing at hand against: " + ", ".join(news))
        dying = [w for w in failed - full if re.search("dehydr|parched|starv", w, re.I)]
        if dying and not self.away(s) and not self.boiling and now - self.begged > 3:  # he would wait at home until it kills him
            self.begged = now
            dry = self.water_known() and not re.search("starv", " ".join(dying), re.I)
            if self.handback("dying", f"{', '.join(dying)}, and nothing at home against it",
                             ({"water": "fetch water now"} if dry else {}) | {"go": "carry on"},
                             self.describe(self.state(), []))[0] == "water":
                self.water(True)

    def thin(self, s):
        """Whether he should eat before he is hungry: too light, and there is enough for it."""
        return bool(re.search("underweight|emaciat|skelet|thin", s.get("weight_feeling", ""), re.I)) and \
            not self.away(s) and self.food_left() >= 1

    def soothe(self):
        """A pill from the pocket when out: pain slows, and the slow are caught."""
        s = self.state()
        if self.away(s) and re.search(self.BAD_PAIN, s["pain"], re.I) and self.dose_due(s) and not self.hostiles(s, 8):
            for pill in self.PILLS:
                if pill in str(self.ask("inv").get("inventory")) and self.activity(f"eat {pill}", other="no"):
                    self.say("had " + pill)
                    self.dose_file.write_text(str(self.hours(s)))
                    return

    PILLS = ["naproxen", "ibuprofen", "aspirin", "acetaminophen", "codeine", "tramadol"]
    ALCOHOL = r"wine|stout|pilsner|\bale\b|lager|beer|seltzer|hobo|vodka|whisk|\brum\b|\bgin\b|sunrise|alcohol|brandy|tequila|liquor|cocktail"

    def pantry(self):
        """What the game's own eating menu offers here, in packs inside packs too, as (name, kcal, quench,
        joy, keeps for less than a month), the menu left open; and the kcal eaten today."""
        r = self.ask("act eat")
        lines = (r.get("text") or []) if r.get("category") == "INVENTORY" else []
        today = int((re.search(r"Today: (\d+) kcal", "\n".join(lines)) or [0, 0])[1])
        if m := re.search(r"Yesterday: (\d+) kcal", "\n".join(lines)):
            self.diet = {"today": today, "yesterday": int(m[1]),
                         **{k.lower(): int(n) for k, n in re.findall(r"(Iron|Calcium|Vitamin C): (-?\d+)%", "\n".join(lines))}}
        found, ends, self.brief = [], None, set()
        for line in lines:
            if "CALORIES" in line and "QUENCH" in line:
                heads = [h for h in ("CALORIES", "QUENCH", "JOY/MAX", "HEALTH", "SHELF LIFE") if h in line]  # empty columns are left out
                ends = [line.index(h) + len(h) for h in heads]
            elif re.match(r"\W*Drugs", line):
                break
            elif ends and re.search(r"[+-]\d", line) and not re.search("rotten|dirty|edible|Can't|tainted", line):
                name = re.split(r"\s{3,}", re.sub(r"^[|\s]*(\w(?=[ ▶]))?[ ▶]*", "", line))[0].strip()
                cut = dict(zip(heads, (line[a:b] for a, b in zip([len(name)] + ends, ends))))
                kcal, quench, joy = (int((re.search(r"[+-]\d+", cut.get(h, "")) or ["0"])[0]) for h in ("CALORIES", "QUENCH", "JOY/MAX"))
                if re.search(r"hour|\b[1-3] days?\b", cut.get("SHELF LIFE", "")):
                    self.brief.add(name)
                found.append((name, kcal, quench, joy, bool(re.search(r"day|\b[1-4] week", cut.get("SHELF LIFE", "")))))
        self.larder = found
        return found, today, r

    # one keeps awake, five slow to a crawl for hours
    STIMULANT = r"cola|energy drink|coffee|caffein|Roy Rogers|Foodplace|Sugar Chomps|karsk"

    def wholesome(self, name):
        """How much that food is worth for the vitamins today's meals still lack: bacon won every time over forty handfuls
        of mulberries, and the vitamin C stood at nothing."""
        holds = vitamin_table().get(plain_name(name), {})
        return 25 * sum(min(1, 4 * part) for word, part in holds.items() if self.diet.get(word, 100) < 65)

    def consume(self, drink):
        """Eat or drink the best thing at hand; its name, or None."""
        s = self.state()  # before the menu opens
        now = self.hours(s)
        thin, light = self.thin(s), re.search("underweight|emaciat|skelet", s.get("weight_feeling", ""), re.I)
        found, today, r = self.pantry()
        if s.get("morale", 0) < 5:  # what tastes good lifts the mood, and what is hated presses it down further
            found = [(name, kcal, quench, 2 * joy, soon) for name, kcal, quench, joy, soon in found]
        self.too_full = False
        best, spoons = [], []
        glasses = [h for h in self.trips.get("glasses", []) if now - 6 < h <= now]
        parched = re.search("dehydr|parched|very", s["thirst"], re.I)  # seltzer and beer quench as well as water
        for name, kcal, quench, joy, soon in found:
            if re.search(self.TOXIC_RAW, name):
                continue
            strong = bool(re.search(self.ALCOHOL, name, re.I))
            if strong and len(glasses) >= (4 if parched else 1):  # one glass is a drink, ten are a poison
                continue
            awake = bool(re.search(self.STIMULANT, name, re.I))
            if awake and 0 <= now - self.trips.get("awake", -99) < 8:
                continue
            if drink and quench >= 10:
                raw = bool(re.match(r"water\b", name))  # out of a pond: only when there is nothing else
                if raw and self.boiling:
                    continue
                best.append((quench / 5 + joy - 60 * strong - 30 * awake - 20 * raw, name))
            elif not drink and kcal >= (40 if soon else 50) and quench < 40 and not strong:
                best.append((kcal / 25 + joy + 10 * soon + min(quench, 0) / 4 + self.wholesome(name), name))
            elif not drink and kcal >= 15 and -10 < quench < 40 and joy > (-10 if light else -6) and not strong:  # bitter greens feed too
                spoons.append((kcal / 25 + joy, name))
        if not drink and today > 3500:  # hunger comes back sooner than the body needs anything
            self.close()
            self.too_full = True
            return None
        if not drink and "eckish" in s["hunger"]:  # who is too light takes sugar too, but no raw flour
            spoons = [a for a in spoons if thin and a[0] > 0 or light and not re.search("flour|starch", a[1])]
        for _score, name in sorted(best or spoons, reverse=True)[:3]:  # sugar, sprinkles, flour: better than nothing
            if r.get("category") != "INVENTORY":
                r = self.ask("act eat")
            first = len(self.messages)
            if self.choose(re.escape(name) + r"(?! \(rotten| \(dirty)", r, take=False) and self.activity("act CONFIRM", other="no") and re.search(
                    "You (eat|drink|consume|swallow|take|slurp|chew)", " ".join(self.messages[first:])):
                if re.search(self.ALCOHOL, name, re.I):
                    self.tipsy = self.trips["tipsy"] = now
                    self.trips["glasses"] = glasses + [now]
                    self.trips_file.write_text(json.dumps(self.trips))
                if re.search(self.STIMULANT, name, re.I):
                    self.trips["awake"] = now
                    self.trips_file.write_text(json.dumps(self.trips))
                return name
            if self.too_full:
                self.close()
                return None
            r = {}
        self.close()
        return None

    def at_base(self):
        """Walk to the very tile of the store at home, the hearth is next to it; False if already there or too far."""
        home = self.base_tile()
        self.to_floor(home)
        pos = self.state()["pos"]
        if not home or home[2] != pos[2] or max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) > 25 or \
                home[:2] == pos[:2]:
            return False
        return self.undisturbed(f"goto @{home[0]},{home[1]}")

    def at_store(self, wanted):
        """At home: walk to where such food or drink stands in the house, each place once a call."""
        home = self.base_tile()
        self.to_floor(home)
        pos = self.state()["pos"]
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

    def met(self, here, route, now):
        """How much of what was met before stands along that way, from map tile @p here."""
        return sum(self.left(h, now) for h in self.trips["hazards"]
                   if min([max(abs(h[0] - here[0] - wx), abs(h[1] - here[1] - wy)) for wx, wy in route] or [9]) <= 1)

    def deaths(self, here, route):
        """How often he died near that way, however long ago: that kind of place stays what it is."""
        home = [p // 24 for p in (self.base_tile() or [0, 0])[:2]]  # that lies on every way
        return sum(h[4] == "died here" and h[:2] != home and min(max(abs(h[0] - here[0] - wx), abs(h[1] - here[1] - wy)) for wx, wy in route) <= 2
                   for h in self.trips["hazards"])

    def town(self, here, route):
        """The part of that way that lies in streets, where the dead stand in crowds."""
        return sum(sum(max(abs(here[0] + wx - bx), abs(here[1] + wy - by)) <= 2 for bx, by in self.built) >= 6
                   for wx, wy in route) / max(1, len(route))

    def options(self):
        """Places worth looting as (score, name, x, y, distance, risk), best first, x and y in map tiles."""
        self.mark()
        s = self.state()
        here = [p // 24 for p in s["pos"][:2]]
        home = [p // 24 for p in (self.base_tile() or s["pos"])[:2]]
        now = self.hours(s)
        found = [(name, here[0] + dx, here[1] + dy) for name, dx, dy in self.do("overmap 15")["places"]]
        built = self.built = [(x, y) for name, x, y in found if first_match(PLACES, name, 3)]
        out = []
        hungry = self.food_left() < 20 * self.mouths()
        base = self.base_tile() or s["pos"]
        lying = [n for at, names in self.seen.items() for n in names
                 if max(abs(a - b) for a, b in zip(map(int, at.split(",")), base)) <= 3]
        # an uncleaned bite festers within half a day, and that kills five times in six
        bare = not any(re.search("antiseptic|disinfect", n) for n in [str(self.ask("inv")), *lying])
        # a big building covers several map tiles: given up at one, it is given up at those beside it
        for at, n in [(a, n) for a, n in self.trips["visited"].items() if n.endswith(" (given up)")]:
            self.trips.setdefault("later", {})[at] = [n[:-len(" (given up)")], 0]  # noted before they came back
            del self.trips["visited"][at]
        later = {at: n for at, (n, until) in self.trips.get("later", {}).items() if until > self.hours(self.state())}
        given_up = [(*map(int, at.split(",")), n) for at, n in later.items() if not re.search("house|home", n)]
        for gx, gy, n in given_up:  # grows while it is read: from tile to tile through the same building
            given_up += [(x, y, n) for name, x, y in found if name == n and max(abs(x - gx), abs(y - gy)) == 1
                         and (x, y, n) not in given_up]
        for name, x, y in found:
            if (x, y, name) in given_up:
                continue
            worth = first_match(PLACES, name, 3)
            if hungry and re.search(r"grocer|supermarket|butcher|food|megastore|restaurant|diner|bakery|cafe|"
                                    r"house|home|apartment|gas station", name):
                worth *= 1.6
            if bare and re.search("pharmac|doctor|clinic|hospital|veterinar|medical", name):
                worth *= 3
            if not worth or f"{x},{y}" in self.trips["visited"] or f"{x},{y}" in later or [x, y] == home \
                    or any(f"{x + i},{y + j}" in self.trips.get("owned", {}) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                continue
            dist = max(abs(x - home[0]), abs(y - home[1]))
            # the way there passes by what was met before
            route = self.do(f"route {x - here[0]} {y - here[1]}").get("route", [])
            met = self.met(here, route, now)
            town = sum(max(abs(x - bx), abs(y - by)) <= 3 for bx, by in built) - 1
            if any(max(abs(x - cx), abs(y - cy)) <= 1 and now - when < 72
                   for cx, cy, when in self.trips.get("cleared", [])):
                town /= 3
            risk = met / 9 + town / 14 + (0 if route else 9)  # in the dark: by day three times that
            out.append((worth / (3 + dist) / (1 + risk) ** 3, name, x, y, dist, risk))
        return sorted(out, reverse=True)

    NO_FOOD = r"rotten|knife|bruised|masher|grater|wheel|board|flour|seeds|cookbook|empty"  # named after food, or not yet food

    def larder_told(self, what=""):
        n = self.food_left()
        soon = min(n, self.trips.get("brief", 0))
        return f"{n} portions {what}".strip() + (f" ({soon} of them spoil within three days)" if soon else "")

    def per_pound(self, name, kcal):
        """The kcal in a pound of it: nuts hold five times what stewed berries do."""
        known = self.trips.setdefault("per_pound", {})
        if name not in known:
            weight = re.search(r"Weight: ([\d.]+) lbs", str(self.ask(f"info {name}")))
            known[name] = round(kcal / float(weight[1])) if weight and float(weight[1]) else 1600
        return known[name]

    def food_left(self):
        """Portions of 400 kcal at home that are eaten gladly, counted from the eating menu when he is there, else as
        last counted: names alone took soy sauce, flowers and a cheese long gone for five meals, and he starved on them."""
        base, s = self.base_tile(), self.state()
        now = self.hours(s)
        if not base:
            return 0
        if s["pos"][2] == base[2] and max(abs(s["pos"][i] - base[i]) for i in (0, 1)) <= 1 and \
                s.get("category", "DEFAULTMODE") == "DEFAULTMODE" and not 0 <= now - self.trips.get("counted", -99) < .1:
            found = self.pantry()[0]
            self.close()
            if (look := self.ask("look 1")).get("items") is not None:  # a meal just taken from a heap still counted as there
                self.note_items(look)
            lying = [n.split(" > ")[-1] for at, names in self.seen.items() for n in names
                     if max(abs(a - b) for a, b in zip(map(int, at.split(",")), base)) <= 1]
            count = {m[2].strip(): int(m[1]) for n in lying if (m := re.match(r"(\d+) x ([^(]+)", n))}
            total = unroasted = brief = 0
            for name, kcal, quench, joy, _soon in found:
                shelled = "shelled hickory nuts" in name  # roasting makes them good
                if kcal < 15 or joy < -2 and not shelled or re.search(self.TOXIC_RAW, name) or re.search(self.ALCOHOL, name, re.I):
                    continue
                before = total
                plain = re.sub(r"^[\d.]+(lbs)? ?|[(].*", "", name).strip()
                if plain in count:
                    total += kcal * count[plain]
                elif m := re.match(r"([\d.]+)lbs", name):  # a heap, told by its weight
                    total += float(m[1]) * self.per_pound(plain, kcal)
                elif m := re.search(r"\(([\d.]+)(m?)L\)", name):  # by the glass
                    total += kcal * max(1, float(m[1]) * (.004 if m[2] else 4))
                else:
                    total += kcal * int((re.match(r"(\d+) ", name) or re.search(r"\((\d+)\)", name) or [0, 1])[1])
                unroasted += (total - before) * shelled
                brief += (total - before) * (name in self.brief)
            self.trips["counted"], self.trips["portions"], self.trips["unroasted"] = now, round(total / 400), unroasted // 400
            self.trips["brief"] = round(brief / 400)
            self.trips_file.write_text(json.dumps(self.trips))
        return self.trips.get("portions", 0)

    @staticmethod
    def left(hazard, now):
        """What is left of that danger: they wander off with the days, slower where the survivor died."""
        if re.search("turret|searchlight", hazard[4]):
            return hazard[2]
        return hazard[2] / 2 ** (abs(now - hazard[3]) / (96 if hazard[4] == "died here" else 48))

    def mark(self):
        """Note the bad places on the game's own map, so that every walk goes around them."""
        s = self.state()
        here, home = ([p // 24 for p in pos[:2]] for pos in (s["pos"], self.base_tile() or s["pos"]))
        now, bad = self.hours(s), {}
        for h in self.trips["hazards"]:
            bad[h[0], h[1]] = bad.get((h[0], h[1]), 0) + self.left(h, now)
        for x, y in [m for m in self.trips.get("marks", []) if bad.get(tuple(m), 0) < 5]:
            self.do(f"unmark {x - here[0]} {y - here[1]}")
        marks = {at: power for at, power in bad.items() if power >= 5}
        for (x, y), power in marks.items():
            radius = min(2 if power >= 12 else 1, max(abs(x - home[0]), abs(y - home[1])) - 2,
                         max(abs(x - here[0]), abs(y - here[1])) - 1)  # else no way leads out of it
            if radius >= 0:
                self.do(f"mark {x - here[0]} {y - here[1]} {radius} enemies, strength {power:.0f}")
        self.trips["marks"] = [list(at) for at in marks]

    def places(self):
        home = [p // 24 for p in (self.base_tile() or self.state()["pos"])[:2]]
        self.say("score, place, map tiles from home, risk: " + "; ".join(
            f"{score:.2f} {name} ({x - home[0]:+d},{y - home[1]:+d}) {risk:.1f}"
            for score, name, x, y, _d, risk in self.options()[:15]))

    def keep_save(self):
        """The way back if a trip ends badly: before-trip-1 is the newest of three."""
        s = self.state()
        self.sore = s["pain"]
        if self.base_tile() == list(s["pos"]):
            self.spare()
        r = self.ask("save")
        if not r["ok"]:  # a menu left open by hand
            self.close()
            r = self.ask("save")
        if not r["ok"]:
            raise Stop(f"not saved: {r.get('error', '')}")
        old = [self.state_dir / f"before-trip-{i}" for i in (1, 2, 3)]
        shutil.rmtree(old[2], ignore_errors=True)
        for a, b in ((old[1], old[2]), (old[0], old[1])):
            if a.exists():
                a.rename(b)
        shutil.copytree(self.state_dir / "user" / "save", old[0])

    def choose(self, text, r, take=True):
        """Put the cursor of an item menu on that line and take it; r is the answer that opened the menu."""
        first, last, rounds = None, None, 0
        for _ in range(200):
            line = " ".join(r.get("highlighted") or [])
            if re.search(text, line):
                if take:
                    self.ask("act CONFIRM")
                return True
            rounds += bool(line) and line == first != last  # things of one name stand below each other
            if r.get("category") != "INVENTORY" or rounds >= 3:
                break
            first, last = first or line, line
            r = self.ask("act DOWN")
        self.close()
        return False

    def cut(self, name):
        """Cut one up with scissors or a knife at hand."""
        for tool in ("office scissors", "scissors", "X-Acto knife", "steak knife"):
            r = self.ask(f"use {tool}")
            if r["ok"]:
                break
        if "Cut up" in str(r.get("menu")):
            r = self.ask("pick Cut up")
        if r.get("category") != "INVENTORY" or not self.choose(rf"\b{name}\b", r):
            self.close()
            raise Stop(f"cannot cut up {name}")
        self.activity("state")

    def apart(self, name):
        """Take one apart that lies at hand: a bedsheet gives eleven cotton sheets, each of them a bandage."""
        with self.lamp_at_home():
            self.activity(f"apart {name}")

    def cotton(self):
        """Fetch the sheets of cotton that were seen near here; answers whether there were any."""
        x, y, z = self.state()["pos"]
        near = []
        for at, names in self.seen.items():
            ax, ay, az = map(int, at.split(","))
            far = max(abs(ax - x), abs(ay - y))
            if az == z and far <= 20 and any(re.search(r"\bcotton sheet", n) for n in names):
                near.append((far, ax, ay, at))
        for _far, ax, ay, at in sorted(near)[:3]:
            if self.do(f"goto @{ax},{ay} 1").get("ok") and self.ask(f"take @{ax},{ay} cotton sheet").get("ok"):
                self.say(f"fetched cotton sheets @{ax},{ay}")
                return True
            self.seen[at] = [n for n in self.seen[at] if "cotton sheet" not in n]
        return False

    def cloth(self):
        """Fetch a bedsheet from somewhere in the house and take it apart."""
        if self.cotton():
            return
        hx, hy, hz = self.base_tile() or self.state()["pos"]
        bed = lambda n: re.search(r"(^|[\s>])(bed ?)?sheets?( \(|$)", n) and not re.search("cotton|steel|plastic|metal", n)
        look = self.ask("look 25 sheet")
        cx, cy, _z = look["center"]
        beds = {(cx + i["dx"], cy + i["dy"], hz) for i in look["items"] if any(map(bed, i["names"]))}
        for at, names in self.seen.items():  # those remembered from the other rooms count as well
            x, y, z = map(int, at.split(","))
            if abs(z - hz) <= 1 and any(map(bed, names)):  # upstairs is the house too
                beds.add((x, y, z))
        for dist, x, y, z in sorted((max(abs(x - hx), abs(y - hy), 2 * abs(z - hz)), x, y, z) for x, y, z in beds)[:4]:
            if dist <= 1:
                break
            if dist <= 25 and self.to_floor((x, y, z)) and self.do(f"goto @{x},{y} 1").get("ok") and self.ask(f"take @{x},{y} sheet").get("ok"):
                self.at_base()
                break
            at = f"{x},{y},{z}"
            self.seen[at] = [n for n in self.seen.get(at, []) if not bed(n)]
        else:
            self.at_base()
            raise Stop("no bedsheet in the house")
        self.apart("sheet")

    def carried_bandages(self):
        return sum(int(n or 1) for n in re.findall(
            r"(?:(\d+) x )?(?:makeshift |adhesive |bleached |boiled )*bandage", str(self.ask("inv")["inventory"])))

    def bandages(self, enough=9):
        """Some to take along: a wound that bleeds does not wait until home."""
        for _ in range(10):
            have = self.carried_bandages()
            if have >= enough:
                return
            look = self.ask("look 6 bandage")
            lying = [i for i in look["items"] if any("progress" not in n for n in i["names"])]
            if lying:
                cx, cy, _z = look["center"]
                self.do(f"take @{cx + lying[0]['dx']},{cy + lying[0]['dy']} bandage")
                continue
            try:
                if not self.ask("look 1 cotton sheet")["items"] and "bedsheet" not in self.lacking:
                    try:
                        self.cloth()
                    except Died:
                        raise
                    except Stop as why:
                        self.say(f"no cloth: {why}")
                        self.lacking.add("bedsheet")
                try:
                    self.make("makeshift bandage")
                except Died:
                    raise
                except Stop:  # out of cotton patches, duct tape and antiseptic
                    self.make("3 bandage")
            except Died:
                raise
            except Stop as why:
                self.say(f"only {have} bandages: {why}")
                return

    def dark(self, s, margin=0.0):
        """Trips are for the night: most of them see 40 m by day and 3 m in the dark."""
        return not 4 - margin <= self.clock(s) <= 21.5

    def out_hours(self, s, margin=0.0):
        """Whether it is the time for trips, by day or by night as whoever watches has marked it (`auto hours day`).
        By day there is light enough to see what comes and to get home; by night most of them see little."""
        if self.trips.get("hours") == "day":
            return 5 - margin <= self.clock(s) <= 17
        if self.dusk():
            return 18.5 <= self.clock(s) <= 20 or 4.5 <= self.clock(s) <= 6  # or the first light, with the whole day to heal after it
        return self.dark(s, margin)

    def dusk(self):
        """Without a lamp nothing is found in a dark house: then the last light is for the search, the dark for the way home."""
        return self.trips.get("hours", "dusk" if self.trips.get("no_lamp") else "") == "dusk"

    def fit_for_trip(self, hp=4, pain=True):
        """Sleep and heal at home until it is the time for trips."""
        dry = -99
        self.kitchen()
        for _ in range(48):
            self.needs()
            s = self.state()
            parched = re.search("dehydr|parched", s["thirst"], re.I)
            fit = not self.unfit(s) and self.worst_hp(s) >= 3 and re.search("thirst", s["thirst"], re.I)
            now = self.hours(s)  # with few jugs it stays low, so once; but with nothing left again and again, also by day
            if dry < 0 and self.out_hours(s) or now - dry > 2 and (parched or fit and self.water_left() < 0.5):
                dry = now
                self.water_low()
                continue
            if not self.dark(s) and self.worst_hp(s) >= 2:  # what lies about the house gets up again
                self.pulp(15)
            again = self.hours(s) - self.trips.get("back", -99) < 6  # the second trip of a night starts whole
            night = self.out_hours(s, 1) or self.trips.get("hours") != "day" and self.clock(s) >= 17 and not (self.dusk() and self.clock(s) > 20)  # or soon: whoever goes to bed now misses it
            if re.search("dead|exhaust|sleep" if night else "tired|exhaust|sleep", s["tiredness"], re.I):
                self.sleep()  # by day if it can wait that long, or the days turn round
            elif "portal storm" in str(s.get("weather")).lower() or not (self.out_hours(s) and self.out_hours(s, 1)) or self.worst_hp(s) < (4.2 if again else hp) or \
                    min(map(self.bars, s["hp"].values())) < 3 or \
                    pain and re.search("moderate|distract|" + self.TOO_SORE, s["pain"], re.I):
                day = s["date"]
                if 7 <= self.clock(s) <= 18.5 and self.worst_hp(s) >= 4 and self.bars(s["stamina"]) >= 4 and \
                        not self.unfit(s) and not re.search("moderate|distract|" + self.TOO_SORE, s["pain"], re.I) and self.trips.get("siege", [""])[0] != day + str(int(self.clock(s)) // 2) and \
                        "storm" not in str(s.get("weather")).lower() and self.carried_bandages():
                    self.trips["siege"] = [day + str(int(self.clock(s)) // 2)]
                    if not self.thin_out():
                        self.siege()
                    continue
                self.to_den()
                self.pass_time(60)
            else:
                self.rest(60, 4.5, False)
                self.bandages()
                if self.out_hours(self.state(), 1):  # else too late for tonight: on to the next one
                    break
        self.arm()
        self.festers = False
        if "antiseptic" not in str(self.ask("inv")):  # a bite on the way festers before he is back
            self.ask("take antiseptic")
            self.ask("take 20 alcohol wipe")
        s = self.state()
        if "soap bar" not in str(self.ask("inv")) and self.ask("take soap bar").get("ok"):  # for wounds on the way
            n = sum(map(int, re.findall(r"(\d+) x soap bar", str(self.ask("inv")))))
            if n > 4:
                self.ask(f"drop {n - 4} soap bar")
        if self.worst_hp(s) < 3 or not self.out_hours(s, 1):
            raise Stop("still not fit to go out: " + self.describe(s, []))

    def clock(self, s):
        at = datetime.fromtimestamp(self.hours(s) * 3600)
        return at.hour + at.minute / 60

    def bright_spot(self):
        """Walk to where there is light enough to work at home by day: a room without a window is black even at noon."""
        s, home = self.state(), self.base_tile()
        if s.get("light") != "very dark":
            return True
        if not home or self.away(s) or self.dark(s):
            return False
        if s["pos"][2] < 0:  # no window in a cellar: up the stairs, the day is there
            try:
                self.climb(s, s["pos"][2] + 1)
            except Stop:
                return False
            s = self.state()
            if s["pos"][2] < 0 or self.hostiles(s, 20):
                self.to_floor(home)
                return False
            if s.get("light") != "very dark" and not s["outside"]:
                return True
        x, y = s["pos"][:2]
        spots = [tuple(self.trips["bright"])] if "bright" in self.trips else []
        for (dx, dy), _far in sorted(self.spread(s, [(0, 0)]).items(), key=lambda a: a[1]):
            at = x + dx, y + dy
            if max(abs(at[0] - home[0]), abs(at[1] - home[1])) <= 12 and all(max(abs(at[0] - a), abs(at[1] - b)) > 3 for a, b in spots):
                spots.append(at)
        for at in spots[:8]:
            if self.undisturbed(f"goto @{at[0]},{at[1]}", 2):
                s = self.state()
                if s.get("light") != "very dark" and not s["outside"]:
                    self.trips["bright"] = s["pos"][:2]
                    return True
        return False

    WASHER = "washing kit"

    def wash(self):
        """What is worn and filthy spoils the mood all day, and with it the focus: washed with soap and water, 2 L for each litre."""
        def filthy():
            return [n for n in self.ask("gear").get("worn", []) if "(filthy)" in n]

        if not (before := filthy()):
            return
        found = self.ask(f"look 20 {self.WASHER}").get("items", [])
        held = self.WASHER in str(self.ask(f"inv {self.WASHER}").get("inventory", []))
        if not found and not held and "washer" in self.trips:  # where it was used last, a room further
            if self.undisturbed("goto @{},{}".format(*self.trips["washer"]), 2):
                found = self.ask(f"look 20 {self.WASHER}").get("items", [])
        if not found and not held:
            if self.WASHER not in self.ask(f"recipes {self.WASHER}").get("can_make", {}):
                return
            if not self.bright_spot() or not self.make(self.WASHER):
                return
            found = self.ask(f"look 20 {self.WASHER}").get("items", [])
        if not self.bright_spot():
            return
        if found and not held:
            look = self.ask(f"look 20 {self.WASHER}")
            (x, y), item = look["center"][:2], look["items"][0]
            at, here = (x + item["dx"], y + item["dy"]), self.state()["pos"][:2]
            if max(abs(at[0] - here[0]), abs(at[1] - here[1])) > 1:  # too big for a bag
                self.haul(f"@{at[0]},{at[1]}", f"@{here[0]},{here[1]}", self.WASHER)
        self.trips["washer"] = self.state()["pos"][:2]
        r = self.ask(f"use {self.WASHER}")
        if r.get("category") != "INVENTORY":
            self.close()
            return self.say(f"cannot wash: {' '.join(r.get('messages', [])) or r.get('error', '')}")
        keep, chosen = 24, []  # a quarter of a litre each: six litres stay for drinking

        def needs():
            text = "\n".join(self.ask("screen").get("text", []))
            return [tuple(map(int, m.groups())) if (m := re.search(what + r"\s+(\d+)/\s*(\d+)", text)) else (1, 0)
                    for what in ("Water", "Cleanser")]

        lines = self.ask("screen").get("text", [])
        start = next((i for i, line in enumerate(lines) if "Items worn" in line), len(lines))
        for line in lines[start + 1:]:
            if not (m := re.match(r"\W*(\w) - (.*\(filthy\))", line)):
                break
            self.ask(f"key {m[1]}")
            (water, there), (soap, bars) = needs()
            if water > there - keep or soap > bars:
                self.ask(f"key {m[1]}")
            else:
                chosen.append(m[2])
        if not chosen:
            self.close()
            return self.say("nothing washed: too little water or soap")
        self.activity("act CONFIRM")
        left = filthy()
        self.say(f"washed: {len(before) - len(left)} of {len(before)} filthy things worn" + (f", left: {', '.join(left)[:120]}" if left else ""))

    def care(self, s):
        """Once in six hours at home, before anything goes wrong: clean clothes, and a treat for a low mood."""
        now = self.hours(s)
        if self.away(s) or self.dark(s) or now - self.trips.get("cared", -99) < 6 or self.hostiles(s, 20):
            return
        self.trips["cared"] = now
        self.wash()
        self.at_base()
        if self.state().get("morale", 0) < 10:
            found, _today, r = self.pantry()
            treats = [(joy, name) for name, kcal, _quench, joy, _soon in found
                      if joy > 0 and kcal < 50 and not re.search(f"{self.ALCOHOL}|{self.STIMULANT}|{self.TOXIC_RAW}", name, re.I)]
            if treats and self.choose(re.escape(max(treats)[1]), r, take=False):
                self.activity("act CONFIRM", other="no")
                self.say(f"a treat for the mood: {max(treats)[1]}")
            self.close()
        s = self.state()
        why = ", ".join(f"{k} {v:+d}" for k, v in sorted(s.get("morale_reasons", {}).items(), key=lambda a: a[1])[:5])
        self.say(f"mood {s.get('morale')} ({why or 'nothing weighs on it'}), focus {s.get('focus')} heading for {s.get('focus_heads_for')}")

    FOCUSED = 50  # what is learned is this share of what could be, and learning itself wears it down

    def shelf(self):
        """The books at hand, by the game's own reading list. @return what each can teach as {name: (skill, up to, time)}, and those read for fun."""
        r = self.ask("act read")
        teach, fun, part = {}, [], ""
        for line in (r.get("text") or []) if r.get("category") == "INVENTORY" else []:
            line = re.sub(r"^[|\s]*(\w(?=[ ▶]))?[ ▶]*", "", line).strip()
            if re.match(r"Manuals|Books", line):
                part = line.split()[0]
            elif m := re.match(r"(.+?) \(\d+\)\s+(.+?) to (\d+) \(\d+\)\s+(.*?)[|\s]*$", line):
                teach[m[1]] = m[2], int(m[3]), m[4]
            elif part == "Books" and (m := re.match(r"(.+?) \(\d+\)", line)):
                fun.append(m[1])
        self.close()
        return teach, fun

    def carry_up(self, pieces):
        """Take what lies in the store along to where there is light to work by. @return whether he stands there with it."""
        names = ", ".join(dict.fromkeys(pieces))
        home = self.store_tile()
        if names and self.state()["pos"] == home:
            self.ask("haul " + names)
        try:
            return self.bright_spot()
        finally:
            self.ask("haul")

    def carry_down(self, pieces):
        """What is left of it goes back into the store."""
        names = ", ".join(dict.fromkeys(pieces))
        if names and not self.hostiles(self.state(), 20):
            self.ask("haul " + names)
        self.at_base()
        self.ask("haul")

    def equip(self, s):
        """Once a day by daylight: make a clearly better weapon than all at hand, or clothes for what is bare. What is
        missing for it is remembered for the next trip."""
        now = self.hours(s)
        if self.away(s) or self.dark(s) or self.hostiles(s, 20) or self.bars(s["stamina"]) < 3 or now - self.trips.get("equipped", -99) < 20:
            return False
        self.trips["equipped"] = now
        self.at_base()
        known = self.ask("recipes gear").get("gear", {})

        def worth(e):
            m = re.search(r"per second ([\d.]+)", e["what"])
            return float(m[1]) if m else 99 if "shoes" in e["what"] else 0

        def hours(e):
            m = re.search(r"(\d+) (hour|day)", e["time"])
            return int(m[1]) * (24 if m[2] == "day" else 1) if m else 0

        ranked = sorted(known, key=lambda n: -worth(known[n]))
        near = sorted((n for n in ranked if "missing" in known[n]), key=lambda n: len(known[n]["missing"]))  # the least is missing
        kinds = [[n for n in near if kind in known[n]["what"]][:2] for kind in ("weapon", "shoes", "bare skin")]
        self.trips["wanted"] = [f"{n} ({known[n]['what']}): {known[n]['missing'][:160]}" for two in itertools.zip_longest(*kinds) for n in two if n][:5]
        can = [n for n in ranked if "time" in known[n] and self.clock(s) + hours(known[n]) < 20.5][:6]
        if not can:
            return False
        options = {f"make_{i + 1}": f"make {n}: {known[n]['what']}; takes {known[n]['time']}, uses up {known[n]['uses'] or 'nothing'}"
                   for i, n in enumerate(can)}
        options["nothing"] = "make none of it today; think of it again tomorrow"
        choice = self.judge("equip", f"{self.describe(s, [])} The survivor is {s['hunger'] or 'fed'}, {s['thirst'] or 'not thirsty'}, "
                            f"{s['tiredness'] or 'awake'}. At home behind locked doors, {20.5 - self.clock(s):.0f} hours of daylight left.",
                            "Should the survivor make something better to fight with or to wear now? It serves for weeks; "
                            "what is used up should not be needed for something better.", options, next(iter(options)))
        if choice == "nothing":
            return False
        name = can[int(choice.split("_")[1]) - 1]
        pieces = known[name]["pieces"]
        if not self.carry_up(pieces):
            self.say(f"no place with light to make {name}")
            self.carry_down(pieces)
            return False
        try:
            made = self.make(name)
        except Stop as why:
            self.say(str(why))
            made = False
        if made:
            if "weapon" in known[name]["what"]:
                self.arm()
            else:
                self.ask(f"wear {name}")
                self.close()
            self.say(f"made for the survivor: {name}, {known[name]['what']}")
        self.carry_down(pieces)
        return True

    def lessons(self, s, store):
        """All that would teach something here and now, as {what it is: (skill, what to do)}, the weakest skills first.
        @p store is what could be made of what lies in the store: the light to work by may be far from it."""
        skills = s.get("skills", {})
        r = self.ask("recipes practice")
        for part in ("practice", "lessons"):
            here = r.setdefault(part, {})
            for name, e in store.get(part, {}).items():
                if "time" in e and "time" not in here.get(name, {}):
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
        for name, (skill, up_to, chapter) in self.shelf()[0].items():
            if (level := skills.get(skill, 0)) < up_to:
                found.append((level, f"read {name}: {skill}, now {level}, leads up to {up_to}, a chapter takes {chapter}", skill, ("read", name, [])))
        few, seen = [], {}
        for one in sorted(found, key=lambda a: a[0]):  # three ways to get better at a thing are enough to choose from
            seen[one[2]] = seen.get(one[2], 0) + 1
            if seen[one[2]] <= 3:
                few.append(one)
        return few[:16]

    def train(self):
        """Learn something at home while nothing else is to be done and the mind is fresh, or cheer up over a novel while
        it is not. @return whether time went by with it."""
        s = self.state()
        if self.away(s) or self.dark(s) or self.hostiles(s, 20) or self.bars(s["stamina"]) < 3 or self.hours(s) < self.trips.get("no_training", -99):
            return False
        if s.get("focus", 0) < self.FOCUSED:
            return s.get("morale", 0) < 10 and self.novel(s)
        self.at_base()
        store = self.ask("recipes practice")
        if not self.bright_spot():  # first of all: what can be made depends on what lies near
            self.trips["no_training"] = self.hours(s) + 2
            self.say("no training: no place with light to work by")
            return False
        few = self.lessons(s, store)
        if not few:
            self.trips["no_training"] = self.hours(s) + 24
            return False
        options = {f"learn_{i + 1}": what + (f"; {use}" if (use := first_match(UNLOCKS, skill, "")) else "")
                   for i, (_level, what, skill, _do) in enumerate(few)}
        options["rest"] = "only rest: the body needs it more"
        choice = self.judge("train", f"{self.describe(s, [])} The survivor is {s['hunger'] or 'fed'}, {s['thirst'] or 'not thirsty'}, "
                            f"{s['tiredness'] or 'awake'}. Focus {s['focus']} of 100: the more, the more is learned. "
                            f"Skills: {', '.join(f'{k} {v}' for k, v in s.get('skills', {}).items())}. At home behind locked doors, nobody near, an hour to spare.",
                            "What should the survivor learn in this quiet hour? What unlocks or saves most comes first; do not use up what is needed.",
                            options, next(iter(options)))
        if choice == "rest":
            self.trips["no_training"] = self.hours(s) + 2
            return False
        _level, _what, skill, (how, name, pieces) = few[int(choice.split("_")[1]) - 1]
        try:
            if how == "make":
                carried = pieces and not re.search(re.escape(name), str(self.ask("recipes practice").get("can_make")))
                try:
                    if carried:
                        self.at_base()
                        if not self.carry_up(pieces):
                            raise Stop(f"no light to work by for {name}")
                    self.make(name)
                finally:
                    if carried:
                        self.carry_down(pieces)
            else:
                self.activity(f"read {name}", other="no")
        except Stop as why:
            self.say(str(why))
            self.trips["no_training"] = self.hours(s) + 12
            return False
        then = self.state()
        self.say(f"learned by {name}: {skill} {s.get('skills', {}).get(skill, 0)} to {then.get('skills', {}).get(skill, 0)}, "
                 f"focus {s['focus']} to {then.get('focus')}")
        if self.hours(then) > self.hours(s):
            return True
        self.trips["no_training"] = self.hours(s) + 2
        return False

    def novel(self, s):
        """Read for fun: a low mood keeps the mind from being fresh. @return whether time went by with it."""
        if self.hours(s) < self.trips.get("no_novel", -99):
            return False
        fun = self.shelf()[1]
        if fun and self.bright_spot():
            self.activity(f"read {fun[0]}", other="no")
            then = self.state()
            self.say(f"read {fun[0]}: mood {s.get('morale')} to {then.get('morale')}")
            if then.get("morale", 0) > s.get("morale", 0):
                return True
        self.trips["no_novel"] = self.hours(s) + 12
        return False

    def pass_time(self, minutes):
        end = self.hours(self.state()) + minutes / 60
        self.treat()
        while self.hours(s := self.state()) < end:
            if self.hostiles(s, 8) and self.fight(8) != "alone":
                self.pulp(8)  # or it gets up again, in the house
                continue
            self.needs()
            dry = self.stock is not None and self.stock < .5 and not self.dark(s)  # a day slept away, and he wakes parched
            if re.search("exhaust" if dry else "tired|exhaust", s["tiredness"], re.I):  # sleep heals more than waiting
                self.sleep()
                continue
            self.cool_off()
            if minutes >= 60:
                learned = self.train()
                self.at_base()  # the light to work by may have been upstairs
                if learned:
                    continue
            self.ask("act wait")
            self.ask("pick Wait a while")
            if not self.activity("pick 1 hour" if minutes >= 60 else "pick 30 minutes"):
                self.do("act pause 30")

    def trip(self, times=1):
        for _ in range(times):
            self.home()
            self.pulp(8)
            self.fit_for_trip()
            self.note_items(self.do("look 12"))  # what the store holds now
            found = self.options()
            found = [o for o in found if not self.avoided(o[2], o[3])]
            s = self.state()
            if not self.dark(s, -1) and not self.out_hours(s) and self.hours(s) - self.trips.get("errand", -99) < 3:  # asked and answered: he rests by day
                raise Stop("nothing now that is worth a trip")
            hx, hy = (p // 24 for p in self.base_tile()[:2])
            places, todo = {}, {f"treasure_{i + 1}": a for i, a in enumerate(self.treasure_trips()[:3])}
            todo |= {f"fetch_{i + 1}": a for i, a in enumerate(self.food_spots()[:3])}
            if not self.dark(s, -1):
                todo |= {f"forage_{i + 1}": a for i, a in enumerate(self.wild_places()[:3])}
                todo |= {f"eggs_{i + 1}": a for i, a in enumerate(self.egg_rounds())}
                todo |= {f"wood_{i + 1}": a for i, a in enumerate(self.wood_rounds())}
                todo |= {f"forage_{i + 1}": a for i, a in enumerate(self.wild_places()[:2])}
            if self.water_left() < 5 and self.water_known():
                todo["water"] = self.WATER_TRIP, self.water_trip
            short = ", ".join(f"{k} {self.diet[k]}%" for k in ("iron", "calcium", "vitamin c") if self.diet.get(k, 100) < 60)
            for o in found[:12]:
                if len(places) < 7 and (facts := self.way_facts(o[2], o[3])):
                    near = sum(max(abs(o[2] - bx), abs(o[3] - by)) <= 3 for bx, by in self.built) - 1
                    places[f"{o[2] - hx:+d},{o[3] - hy:+d}"] = (o, f"loot the {o[1]}, {facts}; {near} other buildings near it")
            options = {k: a[0] for k, a in todo.items()} | {k: a[1] for k, a in places.items()}
            if not options:
                raise Stop("nothing left on the map that is worth a trip")
            options["stay"] = "stay in for now and rest" + \
                (", and lure enemies to the door one by one by day" if self.trips.get("hours") != "day" and self.post_file.exists()
                 and self.carried_bandages() else "")
            first = next((k for k, (o, _f) in places.items() if o[5] <= 2.6), "stay")
            choice = self.judge("trip", self.house(s) + " Wanted: food, bandages, antiseptic, skill books, a saw, ammunition"
                                + (", bottles and jugs for water. " if self.stock is not None and self.stock < 3 else ". ")
                                + (f"The food at home lacks vitamins (of the need: {short}); what grows wild has them. " if short else "")
                                + ("There is no working lamp: in a dark house nothing is found. " if self.no_lamp else "")
                                + ("Could be made at home if the missing were found: " + "; ".join(self.trips["wanted"][:3]) + ". "
                                   if self.trips.get("wanted") else "") +
                                "The more buildings close together, the more zombies.",
                                "Where should the survivor go this time, to bring something home and come back alive?",
                                options, first, up=True)
            if choice in todo:
                self.say(f"--- {self.clock_text(s)}: {options[choice][:150]}")
                self.keep_save()
                self.company(options[choice][:150])
                todo[choice][1]()
                self.trips["back"] = self.hours(self.state())
                continue
            if choice in places:
                _v, name, x, y, dist, risk = places[choice][0]
            elif at := re.fullmatch(r"([+-]?\d+),([+-]?\d+)", choice):  # any other, picked by whoever watches
                dx, dy = int(at[1]), int(at[2])
                name, x, y, dist, risk = "place picked by hand", hx + dx, hy + dy, max(abs(dx), abs(dy)), 0
            else:
                raise Stop("nothing tonight that is worth a trip")
            self.say(f"--- {s['date'].split(', ')[-1]} {s['time']}: to the {name}, {dist} map tiles, risk {risk:.1f}")
            self.keep_save()
            self.company(f"go to the {name}, {dist} map tiles away")
            if name == "place picked by hand":
                self.picked_by_hand(x, y)
            else:
                self.visit(x, y, name)

    WATER_TRIP = "fetch water from where it was drawn before, and clean it"

    def water_trip(self):
        self.water(True)
        self.kitchen()

    def picked_by_hand(self, x, y):
        """A map tile named by whoever watches: where he drew water before he draws water, anything else is searched."""
        if any((a // 24, b // 24) == (x, y) for a, b, *_z in self.trips.get("water", [])):
            self.water_trip()
        else:
            self.visit(x, y, "place picked by hand")

    def visit(self, x, y, name):
        """Loot that map tile, and remember how it went."""
        before = len(self.log_lines)
        hx, hy = (p // 24 for p in self.state()["pos"][:2])
        self.chosen = True  # with the dangers on the way told beforehand
        try:
            self.loot(f"{x - hx} {y - hy}")
        finally:
            self.chosen = False
        new = self.log_lines[before:]
        if self.no_lamp and self.dark(self.state()) and "took: nothing" in new:
            self.say("nothing was seen there without a light: it stays on the list")
        elif not any("cut short" in line or line == "took: nothing" for line in new):
            self.trips["visited"][f"{x},{y}"] = name
        else:  # broken off, or nothing seen: once more, then not before some days have changed what stands in the way
            tries = self.trips.setdefault("tries", {})
            tries[f"{x},{y}"] = tries.get(f"{x},{y}", 0) + 1
            if tries[f"{x},{y}"] >= 2:
                self.trips.setdefault("later", {})[f"{x},{y}"] = [name, self.hours(self.state()) + 24 * 5]
        self.trips["back"] = self.hours(self.state())
        self.trips_file.write_text(json.dumps(self.trips))

    @staticmethod
    def clock_text(s):
        return f"{s['date'].split(', ')[-1]} {s['time']}"

    def loot(self, target):
        self.needs()
        self.rest(60, 4.5, False)
        s = self.state()
        if bad := self.unfit(s):
            raise Stop(f"not going out, {bad}: " + self.describe(s, []))
        try:
            self.wear_bag()
            self.flashlight(False)
            self.goggles(self.dark(s, -0.5))
            if target:  # or here
                self.go(target)
                self.snatch(30)  # the best first, while it is quiet
            self.search(24, haul=True)
            self.pulp(12)
            self.food_beside()
        except Died:
            raise
        except Stop as why:
            self.say(f"cut short: {why}")
            self.left_behind("cut short")
            home, pos = self.base_tile(), self.state()["pos"]
            if "too many" in str(why) and home and max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) <= 100:
                self.doorway()
        self.overload()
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
            if self.ask("state").get("category") in ("UILIST", "INVENTORY", "POPUP_WAIT"):  # left open by hand
                self.close()
            if name != "judge":  # its note is free text
                # whoever started a skill is there to be asked: without him and without the model a rule would decide
                self.breaker = "alone" not in args
                args = [a for a in args if a != "alone"]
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
            elif name == "wait":
                self.pass_time(int(args[0]) if args else 60)
            elif name == "treasures":  # what good things lie where, and the way there
                for what, _go in self.treasure_trips():
                    self.say(what)
            elif name == "seen":
                self.find_seen(" ".join(args))
            elif name == "water":
                self.water()
            elif name in ("base", "home", "stash", "outfit", "needs", "secure", "lock_up", "den", "places", "treat", "bandages", "post", "siege", "cook", "butcher", "kitchen", "fill", "water"):
                getattr(self, name)()
            elif name == "apart":
                self.apart(" ".join(args))
            elif name == "door":
                self.door(args[0])
            elif name == "build":
                self.build(args[0], " ".join(args[1:]))
            elif name == "car":
                self.car(args[0])
            elif name == "push":
                self.push(*args[:2])
            elif name == "read":
                self.read(" ".join(args))
            elif name == "smash":
                self.smash(args[0])
            elif name == "pry":
                self.pry(tuple(int(n) for n in args[0].lstrip("@").split(",")))
            elif name == "board":
                self.board(int(args[0]) if args else 10)
            elif name == "cut":
                self.cut(" ".join(args))
            elif name == "make":
                self.make(" ".join(args))
            elif name == "meet":  # whoever is in sight, also if spoken to lately
                for known in self.trips.setdefault("people", {}).values():
                    known.pop("met", None)
                self.meet(self.state())
            elif name == "recover":
                self.recover(" ".join(args))
            elif name == "haul":
                self.haul(args[0], args[1], " ".join(args[2:]))
            elif name == "judge":  # DX DY from home, avoid|risky|fine, and why: told to the model with the other facts
                home = [p // 24 for p in self.base_tile()[:2]]
                self.trips.setdefault("said", {})[f"{home[0] + int(args[0])},{home[1] + int(args[1])}"] = [args[2], " ".join(args[3:])]
            elif name == "hours":  # day|night|dusk: when to go out
                self.trips["hours"] = args[0]
            elif name == "forage":
                self.forage(" ".join(args[:2]), float(args[2]) if len(args) > 2 else 3)
            elif name == "fetch" and len(args) == 2:  # one place, in map tiles from home
                x, y = (p // 24 + int(a) for p, a in zip(self.base_tile(), args))
                if lots := self.food_seen().get((x, y)):
                    self.fetch_from(x, y, lots)
                else:
                    self.say("no food was seen there, or it was fetched lately")
            elif name == "fetch":
                self.fetch_food()
            elif name == "hunt":
                self.hunt(" ".join(args[:2]))
            elif name == "campaign":
                self.campaign(float(args[0]) if args else 24)
            elif name == "trip":
                self.trip(int(args[0]) if args else 1)
            elif name == "loot":
                self.chosen = bool(args)
                self.loot(" ".join(args))
            elif name == "search":
                radius = int(args.pop(0)) if args and args[0].isdigit() else 20
                self.search(radius, " ".join(args))
            else:
                sys.exit(__doc__)
        except Halt as why:
            self.say(f"STOPPED: {why}")
        except Died as why:
            self.say(f"STOPPED: {why}")
            if self.last:  # a place to keep away from
                x, y = (p // 24 for p in self.last["pos"][:2])
                foes = self.hostiles(self.last, 12)
                # by night only the nearest of them were in sight
                self.trips["hazards"].append([x, y, max(25, round(2 * self.danger(foes), 1)), round(self.hours(self.last), 2),
                                              "died here"])
                self.say(f"at map tile {x},{y}: {self.describe(self.last, foes)}")
        except Stop as why:
            self.say(f"STOPPED: {why}")
        self.keep_notes()
        with open(self.state_dir / "messages.log", "a") as log:
            log.write(f"--- {' '.join(words)}\n" + "\n".join(self.messages) + "\n")
        if self.turns_fought:
            self.say(f"({self.turns_fought} turns of fighting)")
        return self.log_lines, self.messages

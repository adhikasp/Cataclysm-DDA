"""What the survivor knows before the first step: monsters, things and places."""
import functools
import json
import re
from pathlib import Path

# How dangerous one of them is, a plain zombie being 1. First match counts.
DANGER = [("amalgamation", 8), ("hulk", 30), ("brute", 9), ("turret", 40), ("soldier", 4), ("shocker", 5), ("tough", 1.8),
          ("spitter", 2.5), ("boomer", 1.5), ("skeleton", 2), ("grabber", 2.5), ("bear", 8),
          ("moose", 6), ("cougar", 5), ("wolf", 3), ("mi-go", 20), ("child", .5), ("brainless", .7),
          ("swimmer", 1.5), ("hunter", 4), ("predator", 7), ("necro", 5), ("zombie", 1),
          ("wasp", 8), ("spider", 5), ("dog", 1.5), ("fungal", 4)]

# The same for every monster by its full name, worked out of the game's data by danger.py.
try:
    RATED = json.loads((Path(__file__).resolve().parents[1] / "danger.json").read_text())
except (OSError, ValueError):
    RATED = {}

BURSTS = re.compile("boomer", re.I)  # never killed at arm's length

# What a player knows about them, for the decider.
HABITS = [("pupating", "armoured and its flesh closes faster than a light weapon cuts it: no fight to win, but it crawls "
           "slower than a healthy walker: walk away early or put a door between you, never let it get a hold"),
          ("feral", "throws stones from afar, so distance does not help, close in or get out of its sight"),
          ("thorny", "slow on its feet, but shoots a dart at whoever it sees from up to some ten metres: the poison halves the "
           "speed, and then everything catches up: get out of its sight, or at it while nothing else is near"),
          ("nomex|firefighter", "its coat takes most of every blow: a long fight, and it is as fast as a walker"),
          ("hunter", "fast, cannot be outrun, leaps from afar"),
          ("pouncer", "much faster than anyone runs and leaps from afar: running only takes the breath and it is there all the same. Stand still "
           "as soon as it comes, get the breath back, strike when it is next to you: a decayed one, rated at five times our strength, was "
           "dead after ten seconds of spear blows, for eight scratches"),
          ("spitter", "spits acid from afar"), ("boomer", "bursts into bile when killed next to you"),
          ("shocker", "shoots lightning"), ("runner", "fast, cannot be outrun"),
          ("dog", "fast, cannot be outrun"), ("grabber", "grabs and holds"),
          ("wasp", "flies much faster than anyone runs and its sting takes the breath, get behind a door"),
          ("amalgamation", "faster than anyone walks, bites and jumps back, again and again; whoever runs with "
           "full breath before it is near has outrun one, tired nobody does; six of ten blows do not even scratch it: keep out of its sight, behind a shut door, where "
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
CHEAP = re.compile(r"casing|replica|\btoy\b|\bbb\b|broken|airsoft|magazine pouch|nail gun|paintball|spill|book|\bmap\b|wrench|socket|ammo box\W*$", re.I)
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
    ("pistol|handgun|rifle|shotgun|submachine|marksman", "the strong dead and the gangs fall before they reach him"),
    ("mechanics", "cars can be repaired and plated"),
    ("electronics", "lamps, radios and batteries can be built"),
    ("devices|lockpick|locksmith", "locked doors and safes open without noise, and traps are seen and disarmed"),
    ("tailoring", "clothes are mended and fitted"),
]

# Weighs next to nothing and is traded for anything; filthy or not.
JEWEL = (r"\b(gold|silver|platinum|diamond|pearl|engagement|wedding|signet|class) (ring|locket|bracelet|necklace|earrings?|watch|hairpin|tiara|"
         r"cufflinks|pendant|medal|coin)\b|\blocket\b|\b(and|with) (gold|silver|platinum) (ring|bracelet|cufflinks|earrings|pendant|tiara)|"
         r"\b(gold|silver|platinum) (bar|ingot)\b")
WORTH = [(GUN, 9), (JEWEL, 3),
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
          r"flashlight|lantern|\blamp\b|thread|needle|\brope\b|duct tape|glue|nail|charcoal|sleeping bag|blanket|"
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
    for file in (Path(__file__).parents[3] / "data/json/items").rglob("*.json"):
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


@functools.cache
def pounds_table():
    """What one portion weighs, by name."""
    table = {}
    for called, i, get in foods():
        m = re.match(r"([\d.]+) ?(mg|kg|g)?", str(get(i, "weight", None) or ""))
        for name in called if m else ():
            table.setdefault(name, float(m[1]) * {"mg": .001, "kg": 1000}.get(m[2], 1) / 453.6)
    return table


def among(pattern, name):
    """Whether the name is one of those that a character's setting speaks of; an empty one speaks of none."""
    return bool(pattern and re.search(pattern, name, re.I))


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


# What belongs in the pockets on every trip: what for, by which names (the first that is there will do), and how many serve it; 0 is
# all there are. More of it is loot like any other, and stays at home.
KIT = [("to break doors open and to strike with", ["Halligan", "pipe mace"], 1), ("to smash and to build with", ["hammer"], 1),
       ("to cut with", ["bread knife"], 1), ("to take things apart", ["screwdriver set"], 1), ("to carry a gun in", ["holster"], 1),
       ("to stun what has hold of him", ["stun gun"], 1), ("against a crowd at the door", ["tear gas"], 2),
       ("to drink", ["plastic bottle > 500mL"], 4), ("to eat when a trip gets long", ["protein ration"], 2),
       ("against bleeding", ["bandage", "gauze", "first aid"], 10), ("against a dirty wound", ["antiseptic"], 1),
       ("to clean a wound", ["alcohol wipe"], 20), ("to wash with", ["soap bar"], 4),
       ("against pain", ["tramadol", "codeine", "acetaminophen", "naproxen", "ibuprofen", "aspirin"], 4), ("to breathe", ["inhaler"], 1),
       ("to make fire", ["lighter", "matches"], 1), ("for light", ["flashlight"], 1),
       ("for light when the battery is empty", ["acetylene lamp", "oil lamp", "kerosene lamp", "lantern"], 1), ("to see in the dark", ["night vision"], 1),
       ("for the lamp and the goggles", ["light battery"], 6), ("to see from afar what waits", ["binoculars"], 1),
       ("to tell the time", ["pocket watch", "smartphone (UPS)"], 1),
       ("to draw them away", ["whistle"], 1), ("against noise", ["ear plugs"], 1)]
# What is part of a thing he wears: never fetched for a trip, and no loot either.
INSETS = [("in front and back of the vest", ["ESAPI ballistic plate"], 2), ("in the sides of the vest", ["side plate"], 2)]
# Of these a heap at home is enough: one more is worth little then, and much while there are hardly any.
ENOUGH = [(r"alcohol wipe|cotton ball", 60), (r"bandage|gauze", 40), (r"antiseptic|disinfect|peroxide", 4), (r"\bnails?\b", 300),
          (r"cotton sheet|blanket", 8), (r"^(?!.* > ).*(?:plastic bottle|glass bottle|gallon jug|canteen)", 12), (r"lighter|matches", 4),
          (r"flashlight", 3), (r"lantern|\blamp\b", 3), (r"battery", 12), (r"thread|needle", 4), (r"hammer|wrench|screwdriver|pliers|scissors|crowbar", 3),
          (r"knife|cleaver", 4), (r"\bpot\b|\bpan\b", 3), (r"backpack|duffel|rucksack|gym bag|messenger bag", 4), (r"candle", 10), (r"\bplank\b", 40)]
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

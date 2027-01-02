"""Cooking, butchering and what the larder holds."""
import json
import re
from contextlib import nullcontext

from .part import Died, Part, Stop
from .skills import skill
from .tables import among, plain_name, pounds_table, vitamin_table


class Kitchen(Part):
    """Cooking, butchering and what the larder holds."""

    NEVER = ""  # food and drink this character does not touch
    DRINKS = True  # a glass now and then

    # raw thing, dish, and whether it is worth a fire of its own; what keeps for years waits for one
    DISHES = [("large slab of uncut bacon", "uncooked bacon", True), ("uncooked bacon", "bacon", True),
              ("chunk of poultry", "cooked poultry", True), ("chunk of meat", "cooked meat", True),
              ("fillet of fish", "cooked fish", True), ("chunk of porkbelly", "cooked fatty meat", True),
              ("scrap of meat", "cooked scrap of meat", False), ("scrap of poultry", "cooked scrap of poultry", False),
              ("scrap of fish", "cooked scrap of fish", False), ("wild vegetables", "cooked wild vegetables", True),
              (r"(?<!boiled )(?<!fried )(?<!scrambled )(?:(?!boiled |fried |scrambled )[\w-]+ ){0,3}egg\b(?! carton)", "boiled egg", True),
              ("uncooked TV dinner", "cooked TV dinner", True), ("raw (?:macaroni|spaghetti)", "boiled noodles", False),
              ("raw potato", "boiled potato", True), ("dried lentils", "cooked lentils", False),
              ("bread flour", "flatbread", True), (r"(?<!bread )flour", "flatbread", True),
              ("handfuls? of elderberries", "cooked elderberries", True),
              (r"(?<!roasted )cattail rhizome", "roasted cattail rhizome", True),
              ("Handful of shelled hickory nuts", "Handful of roasted hickory nuts", True)]
    # how many of the small ones make one boiled egg, and two kinds do not go together; of all others one is enough
    EGGS = {"hummingbird": 100, "chickadee": 34, "sparrow": 17, "waxwing": 17, "woodpecker": 17, "worm snake": 17, "skink": 17,
            "cardinal": 12, "robin": 7, "blue jay": 6, "turtle": 4, "crow": 3, "raven": 3, "pigeon": 3}
    UNROASTED = r"shelled hickory nuts|(?<!roasted )cattail rhizome"  # bitter as they are, good from the fire
    # what the game itself calls toxic before it is cooked
    TOXIC_RAW = r"(?<!cooked )(?:elderberr|fiddlehead|bamboo shoot)|\bsnails?\b|frog's eggs|\broe\b|^[\d ]*morel mushroom|slime glob"
    NUT, NUTS = 30, r"(?<!shelled )(?<!roasted )hickory nuts?\b"  # grams in a handful; those still in the shell
    ANVIL = ("large rock", "bench vise")  # hard enough to crack them on
    FLOUR = 12.5  # grams in a spoon
    COOKS = r"(?<!flower )(?<!flower)\b(?:pot|saucepan|frying pan|kettle|mess kit|survival kit box|dutch oven|wok)\b(?! of)(?! roast)"  # a meal can be cooked in it
    POTS = r"(?:\d+ x )?((?:[a-z]+ )*(?:tin can|pot|saucepan|kettle|frying pan|kit box))$"  # only an empty one boils
    # one keeps awake, five slow to a crawl for hours
    STIMULANT = r"cola|energy drink|coffee|caffein|Roy Rogers|Foodplace|Sugar Chomps|karsk"
    NO_FOOD = r"rotten|knife|bruised|masher|grater|wheel|board|flour|seeds|cookbook|empty"  # named after food, or not yet food

    def start(self):
        self.larder = []  # the last such list of what there is to eat
        self.diet = {}  # what the eating menu last said was eaten, in kcal and in percent of the vitamins needed
        self.brief = set()
        self.bulk = {}  # litres of one portion, by name
        self.too_full = False
        self.full_until = 0
        self.told = False  # to eat by whoever decides: then the taste is no reason not to

    def eat_up(self, told=False):
        """Eat and drink what is at hand until the stomach is full. @p told: it was decided, so bitter things count too."""
        self.notes.at_base()
        self.told = told
        try:
            self.eat_on()
        finally:
            self.told = False

    def eat_on(self):
        had, drink, hungry = [], False, False
        for _ in range(12):
            s = self.game.state()
            hungry = hungry or re.search("hungry|famish|starv", s["hunger"], re.I)  # a glass of water takes the word away, not the hunger
            thirsty = bool(re.search("thirst|dehydr|parched", s["thirst"], re.I))
            drink = thirsty and not (drink and hungry)  # by turns: water alone fills him
            if self.foes.hostiles(s, 15) or re.search("full|engorged", s["hunger"], re.I):
                break
            if not (got := self.consume(drink) or thirsty and self.consume(not drink)):
                break
            had.append(got)
        self.game.say("ate up: " + (", ".join(had) or "nothing at hand"))

    def at_hand(self, pattern, radius=1):
        """How many of those lie within reach, in boxes too, without the rotten."""
        look, n = self.game.ask(f"look {radius}"), 0
        for i in look["items"]:
            for text in i["names"] + i.get("inside", []):
                for m in re.finditer(rf"(?:(\d+) (?:x )?|([\d.]+)(m?)L |([\d.]+)lbs )?(?<!cooked )(?<!in progress )(?:\b{pattern})([^,>]*)", text):
                    much = float(m[2]) / (250 if m[3] else .25) if m[2] else int(m[1] or 1)  # a portion is 250 mL
                    if m[4] and "flour" in pattern:
                        much = float(m[4]) * 453.6 / self.FLOUR
                    elif m[4] and "nuts" in pattern:
                        much = round(float(m[4]) * 453.6 / self.NUT)
                    if (boxes := re.match(r"(\d+) x .*? > ", text)) and m.start() >= boxes.end():  # eleven bottles, and the half litre in each
                        much *= int(boxes[1])
                    n += int(much) * ("rotten" not in m[5] and not re.search(r"\[[\d.]+ L\]", m[5]))  # a puddle is no water
        return n

    def helpings(self, raw, dish):
        """How many of that dish the raw things in reach may make: the game names what is missing only beside a fire."""
        n = self.at_hand(raw)
        if dish != "boiled egg" or not n:
            return n
        kinds = {kind: self.at_hand(rf"(?:[\w-]+ ){{0,2}}{kind} egg\b(?! carton)") for kind in self.EGGS}
        return max(0, n - sum(kinds.values())) + sum(k // self.EGGS[kind] for kind, k in kinds.items())

    def to_cook(self):
        return [(n, raw, dish, own) for raw, dish, own in self.DISHES
                if (n := self.helpings(raw, dish)) and not ("nuts" in dish and not self.nuts_now()) and not self.too_few(raw, dish)]

    def nuts_now(self):
        """How many handfuls of nuts are worth their 24 minutes each: by day only what is needed now, in the evening what makes
        two days of food, until bedtime: with 61 portions at home a whole evening went into twelve, and no lesson was taken."""
        clock, ready = self.sky.clock(self.game.state()), self.food_left() - self.notes.trips.get("unroasted", 0)
        if clock >= 17:
            lacking = 7 * self.people.mouths() - ready
            return min(2 * lacking, max(3, int((23 - clock) / .4))) if lacking > 0 else 0
        return 3 if ready < 1 else 0

    def too_few(self, raw, dish):
        """Whether it cannot be cooked: not enough for one helping, as 15 sparrow eggs where a boiled egg takes 17, or no pan."""
        name = re.sub(r"^\d+ ", "", dish)
        why = str((self.game.ask(f"recipes {name}").get("cannot_make") or {}).get(name, ""))
        if re.search("food cooking of [2-9]", why):  # no pan for it: a spear holds no berries
            return True
        why = why.partition("components are missing:")[2]
        return bool(why and re.search(raw, why))

    def roast(self, tile, dish):
        """Make that dish and keep the fire going for it. Answers whether it is done."""
        name = re.sub(r"^\d+ ", "", dish)
        why = str((self.game.ask(f"recipes {name}").get("cannot_make") or {}).get(name, ""))
        if "components are missing" in why and f"in progress {name}" not in str(self.game.ask("look 1 in progress").get("items")):
            raise Stop(f"too little for {dish}, no fire is lit")  # six small eggs make one dish
        for _ in range(8):
            if self.house.storm_at_work():
                return False
            self.fire.light(tile, 3)  # all that lies in a fire burns at the same time, so a small one lasts longer on the same wood
            if self.crafts.make(dish):
                return True
        return False

    @skill("cook")
    def cook_now(self):
        """Asked for by hand it is the time for it, whatever was put off."""
        self.cook(told=True)

    def cook(self, told=False):
        """Light the hearth beside the store, cook what is raw there, and boil water with what is left of the fire."""
        if why := self.refuge.kept_in(self.game.state()):
            raise Stop(f"no cooking: {why}")
        self.house.home()
        with self.gear.lamp_at_home(), self.gear.coat_off(self.gear.THICK):
            self.water.bring_water()
            self.notes.at_base()
            x, y, _z = self.game.state()["pos"]
            look = [f for word in self.fire.HEARTH for f in self.game.ask(f"look 1 {word}").get("features", [])]
            self.notes.trips["hearthless"] = not look
            if look:
                return self.cook_on(f"@{x + look[0]['dx']},{y + look[0]['dy']}")
        if not self.cook_apart(told):
            if self.water.glasses(False) >= 4 or self.to_cook():
                self.water.purify()
            else:
                self.game.say("nothing to cook, and too little raw water to make clean")

    def cook_apart(self, told=False):
        """The fire may burn elsewhere at home, as outside the door of a cellar: what is to be cooked goes there and comes back.
        False if there is no such fire, nothing to cook, or this is not the time for it."""
        self.from_fire()  # what a round that broke off left out there
        at, s, now = self.notes.trips.get("hearth"), self.game.state(), self.sky.hours(self.game.state())
        food = self.to_cook()
        dry = not self.sky.dark(s) and self.water.glasses(True) < 4 and self.water.glasses(False)
        later = self.notes.trips.get("cook_later", -99)
        if dry and later == self.notes.trips.get("eggs_later"):  # only the food could wait: six litres were fetched ten minutes after, and drunk raw
            later = -99
        if not at or not food and not self.water.worth_boiling() and not self.water.half_boiled() or not told and (
                0 <= now - later < 3 or self.fire.woodless()):
            return False
        if self.sky.dark(s) and not self.notes.wooden(at[2]) and not self.fire.fuel_count(self.fire.fuel(25, floors=True)):
            self.game.say("no cooking now: no wood at home, and trees are broken by day")
            return False
        what = ", ".join(f"{n} {re.sub(r'[(].*?[)]', '', dish)}" for n, _raw, dish, _own in food) or "raw water to boil"
        # with food for a day and a half or less, what lies raw at home is worth the hour or two at the fire
        short = bool(food) and self.food_left() < 9 * self.people.mouths()
        if not told and dry:
            self.game.say("hardly any clean water left: the raw water is boiled now")
            told = True  # nothing to weigh up
        if self.foes.hostiles(s, 20) or not told and self.mind.judge(
                "cook", f"{s['time']}, {s.get('weather')}. {self.foes.describe(s, [])} The fire place is {max(abs(at[0] - s['pos'][0]), abs(at[1] - s['pos'][1]))} steps from the "
                f"store{', up the stairs' if at[2] > s['pos'][2] else ''}; if it is outdoors, its light and smoke can be seen from far in the dark, "
                f"and rain puts it out. Ready to eat at home: {self.larder_told()}. Could be cooked: {what}. {self.water_told()}",
                "Carry the food to the fire place now and cook there? It takes an hour or two.",
                {"cook": "take it there, cook, and bring it back", "later": "not now; think of it again in three hours"}, "cook" if short else "later") != "cook":
            self.notes.trips["cook_later"] = self.notes.trips["eggs_later"] = now
            return False
        if not self.fire.take_starter():
            self.game.say("nothing to light a fire with, so nothing is cooked")
            self.notes.trips["cook_later"] = now
            self.notes.trips.pop("eggs_later", None)
            return False
        if not self.wood_first(at):
            self.notes.trips["cook_later"] = now
            return False
        names, wet = [], self.water.glasses(False) >= 1
        look = self.game.do("look 1")
        self.notes.note_items(look)  # the club for breaking up a bench may lie here, and is asked for at the fire
        water = r"> (?:[\d.]+ ?m?L )?%swater\b"  # a single glass is told without its amount
        wet = wet and any(re.search(water % "", n) for i in look["items"] if (i["dx"], i["dy"]) == (0, 0) for n in i["names"])
        for i in look["items"]:
            for n in i["names"] if (i["dx"], i["dy"]) == (0, 0) else []:
                plain = re.sub(r"^\d+ x |^[\d.]+ ?(?:m?L|lbs) ", "", n)
                if re.match(self.POTS, n.split(" > ")[0]) or self.water.HALF in n or at[2] != self.game.state()["pos"][2] and self.fire.FUEL.match(n) or "rotten" not in n and (
                        any(re.search(r"(?<!cooked )\b" + raw, n) for _n, raw, _dish, _own in food)):
                    names.append(plain.split(" > ")[0])
                elif re.search(water % ("" if wet else "clean "), n):
                    if wet or not any("bottle" in m or "jar" in m for m in names):  # one is enough for the pot
                        names.append(plain.split(" > ")[0])
        if wet or any(self.water.HALF in n for n in names):  # the bottles the raw water came in were brought home empty
            here = (n for i in look["items"] if (i["dx"], i["dy"]) == (0, 0) for n in i["names"])
            names += [re.sub(r"^\d+ x ", "", n) for n in here if self.water.EMPTY.search(n)]
        store = self.notes.store_tile()
        self.walking.grab(", ".join(dict.fromkeys(names)), "@{},{}".format(*store))
        broke = None
        try:
            self.walking.to_floor(at)
            self.work.undisturbed(f"goto @{at[0]},{at[1]} 1")
            s = self.game.state()
            self.walking.let_go()
            if s["pos"][2] != at[2] or max(abs(at[0] - s["pos"][0]), abs(at[1] - s["pos"][1])) != 1:
                self.game.say("did not get to the fire place with it")
                return True
            self.notes.trips["at_fire"] = self.fire.fire_side = s["pos"]
            if not any(self.game.ask(f"look 1 {word}").get("features") for word in self.fire.HEARTH):
                del self.notes.trips["hearth"]
                self.game.say("the fire place is gone")
                return True
            self.cook_on(f"@{at[0]},{at[1]}")
        except Died:
            raise
        except Stop as e:
            broke = e  # as for want of wood: what was carried there comes home first, or he sits at home without a bottle
        finally:
            # a way that is shut ends the round: nobody goes on his next trip with the larder in tow
            self.walking.let_go(there=not self.walking.dragged or self.game.state()["pos"] == store)
            self.fire.fire_side, fled, self.house.sheltering = None, self.house.sheltering, False
        if fled:  # the food waits out there: an hour later it is fetched, or cooked on
            self.notes.at_base()
            self.notes.trips["cook_later"] = now = self.sky.hours(self.game.state())
            self.game.say("went in from the storm, the food stays at the fire for now")
            self.days.pass_time(60)
            self.notes.trips["cook_later"] = now - 2
        try:
            self.from_fire()
        except Died:
            raise
        except Stop as e:
            broke = broke or e
        if broke:
            raise broke
        if not fled and self.water.glasses(True) >= 4:  # asked again at once he went back out at nine, and came home at midnight
            self.notes.trips["cook_later"] = self.sky.hours(self.game.state())
        return True

    def wood_first(self, at):
        """Wood lies at the fire place before food and water are carried there: on Aug 26 all stood out there, and there was nothing to burn.
        @return whether there is some."""
        ready = lambda: self.notes.wooden(at[2]) or self.fire.fuel_count(self.fire.fuel(25, floor=at[2])) + self.fire.fuel_count(self.fire.fuel(0)) >= 5
        if ready() or self.game.state()["pos"][2] == at[2]:  # on the same floor what lies in the house is found from the fire
            return True
        if not self.sky.dark(self.game.state()):
            self.fire.stock_wood(2)
        if not ready():
            self.game.say("nothing is carried to the fire place: there is too little wood")
            self.notes.trips["woodless"] = [self.sky.hours(self.game.state()), self.fire.at_home()]
            return False
        return True

    def water_told(self):
        """How much there is to drink, and what only waits for a fire."""
        clean, raw = self.water.glasses(True) / 4, self.water.glasses(False) / 4
        return f"Clean water to drink at home: {clean:g} L" + (", nothing else is safe to drink" if clean < 1 else "") + (
            f"; {raw:g} L of raw water could be boiled" if raw else "") + (
            "; a pot of water stands half boiled and only needs the fire again" if self.water.half_boiled() else "") + "."

    @staticmethod
    def bare(name):
        """Without numbers, contents and state."""
        return re.sub(r" \(.*", "", re.sub(r"^\d+ x |^[\d.]+ ?(?:m?L|lbs) ", "", name).split(" > ")[0])

    def fell_on_the_way(self, left):
        """Where most of @p left lies near the fire place, if not under his feet: the load had dropped two steps from there, he found
        nothing where he had cooked, and nuts, jugs and the pot stayed behind the door."""
        s, want = self.game.state(), {self.bare(n) for n in left}
        here = [(sum(self.bare(n) in want for n in item["names"]), -max(abs(item["dx"]), abs(item["dy"])), item)
                for item in self.game.ask("look 8").get("items", [])]
        most, _far, item = max(here, key=lambda h: h[:2], default=(0, 0, None))
        return [s["pos"][0] + item["dx"], s["pos"][1] + item["dy"]] if most and (item["dx"] or item["dy"]) else None

    def from_fire(self):
        """Bring home what was carried to the fire place; the wood stays there."""
        at = self.notes.trips.get("at_fire")
        if not at or self.foes.hostiles(self.game.state(), 20):
            return
        brought, left, store = [], [], self.notes.store_tile()
        for n in range(3):  # on Aug 3 the load was let go at the second step, and all the water stood outside for eleven hours
            # having just come from there he goes back for the rest, and so he does for his water; else it waits until he may go out
            with self.refuge.leave() if n or self.water.glasses(True) < 4 else nullcontext():
                try:
                    self.walking.to_floor(at)
                    self.work.undisturbed(f"goto @{at[0]},{at[1]}")
                except Stop:
                    if not self.refuge.refused:
                        raise
                    self.game.say(f"what is at the fire place stays there for now: {self.refuge.refused}")
                    return
            if self.game.state()["pos"] != at:
                return
            if left and (fell := self.fell_on_the_way(left)):
                self.work.undisturbed("goto @{},{}".format(*fell))
            names = [n for n in self.underfoot()
                     if not re.search(r"splintered wood|plank|wood block|stick$|twig|log$|ash|rock$|water.* \[[\d.]+ L\]", n)]  # nor what was spilled
            if not names:
                break
            self.walking.grab(", ".join(dict.fromkeys(names)), "@{},{}".format(*store))
            self.walking.to_floor(store)
            self.notes.at_base()
            self.walking.let_go()
            if self.game.state()["pos"] != store:
                return
            home = {self.bare(n) for n in self.underfoot()}
            brought += [n for n in names if self.bare(n) in home]
            left = [n for n in names if self.bare(n) not in home]
            if not left:
                break
            self.game.say("did not come along from the fire place: " + ", ".join(left))
        else:
            return
        del self.notes.trips["at_fire"]
        self.game.say("brought home from the fire place: " + (", ".join(dict.fromkeys(brought)) or "nothing"))

    def stray_water(self):
        """Clean water that stands elsewhere at home, on another floor too, comes to the store before raw water is drunk or boiled: a fight
        made him drop the jerrycan in the doorway, and for fifteen hours he walked past four litres of it and drank from the pond.
        With none of it left, the raw water too: six litres stood at the top of the stairs while there was "too little to make clean"."""
        store = self.notes.store_tile()
        if not store or self.notes.trips.get("at_fire") or self.water.glasses(True) >= 4:
            return
        for kind in ("clean ", "") if self.water.glasses(False) < 4 else ("clean ",):
            for at, names in self.notes.seen.items():
                x, y, z = (int(n) for n in at.split(","))
                if abs(z - store[2]) <= 1 and 1 < max(abs(x - store[0]), abs(y - store[1]), 2 * abs(z - store[2])) <= 15 and \
                        not self.refuge.of_den(x, y, z) and any(re.search(rf"> (?:[\d.]+ ?m?L )?{kind}water(?: \((?!dirty)[a-z]+\))*$", n) for n in names):
                    self.game.say(f"{kind or 'raw '}water stands at @{x},{y},{z}: it is brought to the store")
                    self.notes.trips["at_fire"] = [x, y, z]
                    return self.from_fire()

    def underfoot(self):
        """What lies on his own tile, by name without numbers and contents."""
        return [re.sub(r"^\d+ x |^[\d.]+ ?(?:m?L|lbs) ", "", n).split(" > ")[0] for i in self.game.ask("look 1")["items"]
                if (i["dx"], i["dy"]) == (0, 0) for n in i["names"]]

    def bring_pot(self):
        """Nothing boils without a pot: one that lies elsewhere on this floor of the house is fetched to the fire."""
        x, y, z = self.game.state()["pos"]
        if self.water.free_pot():
            return
        for at, names in list(self.notes.seen.items()):
            px, py, pz = (int(n) for n in at.split(","))
            pot = next((m[1] for n in names if (m := re.match(self.POTS, n.split(" > ")[0]))), None)
            if not pot or pz != z or not 1 < max(abs(px - x), abs(py - y)) <= 15:
                continue
            self.work.undisturbed(f"goto @{px},{py} 1")
            self.work.undisturbed(f"take @{px},{py} 1 {pot}")
            taken = pot in str(self.game.ask(f"inv {pot}").get("inventory"))
            self.notes.note_items(self.game.do("look 2"))  # somebody may have taken it
            self.work.undisturbed(f"goto @{x},{y}")
            if taken:
                self.game.ask(f"drop {pot}")
                self.game.say(f"brought a {pot} to the fire")
                self.water.free_pot()
                return

    def cook_on(self, tile):
        """Cook what is raw in reach on the hearth on that tile, and boil water with what is left of the fire."""
        with self.gear.lamp_at_home(), self.gear.coat_off(self.gear.THICK):
            made = []
            self.bring_pot()
            self.water.pour_out()
            self.water.sip(tile)
            # a fire that went out leaves the food half done: that comes first, it holds all that went into it
            lying = str(self.game.ask("look 1 in progress").get("items"))
            for dish in {dish for _raw, dish, _own in self.DISHES if f"in progress {dish}" in lying}:
                made += [f"the half done {dish}"] * self.roast(tile, dish)
            if self.water.glasses(True) < 4 and (self.water.worth_boiling() or self.water.half_boiled()):
                self.water.boil(tile, 16)  # before the last wood goes for nuts: thirst comes sooner than hunger
            for raw, dish, _own in self.DISHES:
                n = self.helpings(raw, dish)  # asked as it comes: the slices come before the frying
                n = min(n, 4) if dish == "boiled noodles" else min(n, 20) if "berries" in dish else n  # cooked they keep no longer
                if n and "nuts" in dish:
                    n = min(n, self.nuts_now())
                if dish == "flatbread":  # 11 spoons and two glasses each
                    n = min(n // 11, 3)
                need = {"boiled noodles": 1, "flatbread": 2}.get(dish, 0)  # glasses for each
                if n and self.water.glasses(True) < need * n:
                    if self.water.glasses(False):
                        self.water.boil(tile, 16)
                    n = min(n, self.water.glasses(True) // need)
                most = 1 if dish == "flatbread" else 20 if re.search("nuts|berries|rhizome|^bacon$", dish) else 4
                freed = False
                while n > 0:
                    some = min(n, most)
                    try:
                        done = self.roast(tile, f"{some} {dish}")
                    except Stop as e:
                        if not freed and "with boiling" in str(e) and self.water.free_pot():
                            freed = True  # the last of the clean water went into the pot, and 30 eggs were carried home raw
                            continue
                        self.game.say(f"{some} {dish}: {e}")
                        if some > 1 and re.search("too little|missing", str(e)):  # two kinds of egg do not go in one pot
                            most = some // 2
                            continue
                        break
                    if not done:
                        break
                    n -= some
                    made.append(f"{some} {dish}")
            for _ in range(2):  # what is half boiled comes first, then what is raw
                if not self.water.worth_boiling() and not self.water.half_boiled() or not self.water.boil(tile, 16):
                    break
            self.gear.arm()
        self.game.say("cooked: " + (", ".join(made) or "nothing"))

    # what comes off a carcass, and the carcass that could not be cut up
    CUTS = ["corpse of a", "meat", "fat", "liver", "heart", "lung", "stomach", "offal", "brain", "kidney", "sweetbread", "bone",
            "sinew", "tendon", "hide", "pelt", "skin", "feather", "blood"]

    @staticmethod
    def way_to_cut(r):
        """Full butchery for most of the meat, the quick one where that takes longer than it is worth, or neither.
        A chick killed with a spear took three hours, and the next one rotted meanwhile."""
        took = {}
        for entry in (r.get("menu") or {}).get("entries", []):
            if (way := re.search(r"(Quick|Full) butchery", entry)) and "(disabled)" not in entry:
                took[way[0]] = sum(int(n) * m for n, unit in re.findall(r"(\d+) (hour|minute)", entry) for m in [60 if unit == "hour" else 1])
        return next((way for way, most in (("Full butchery", 60), ("Quick butchery", 45)) if took.get(way, 999) <= most), None)

    @skill("butcher")
    def butcher(self):
        """Cut up the fresh game that lies beside the store, or was brought along: by day where there is light for it.
        Two birds rotted in a cellar without a lamp, where every way to cut them up was refused with "can't see!"."""
        done = 0
        with self.gear.lamp_at_home():
            self.notes.at_base()
            self.game.ask("drop corpse of a")
            if not self.game.ask("look 1 corpse of a")["items"]:
                return self.game.say("butchered 0")
            moved = self.game.state().get("light") == "very dark"
            if moved and not self.learning.carry_up(["corpse of a"]):
                self.learning.carry_down(["corpse of a"])
                return self.game.say("butchered 0: no light to do it by")
            at = self.game.state()["pos"]
            for _ in range(6):
                look = self.game.ask("look 1 corpse of a")
                names = [(n, i) for i in look["items"] for n in i["names"] for n in n.split(", ")
                         if re.search("corpse of a " + self.foes.PREY[1:], n) and "rotten" not in n]
                if not names:
                    break
                name = re.search("corpse of an? ([a-z ]+)", names[0][0])[1].strip()
                x, y, _z = look["center"]
                self.game.do(f"goto @{x + names[0][1]['dx']},{y + names[0][1]['dy']}")
                self.game.ask("act butcher")
                way = self.way_to_cut(self.game.ask(f"pick {name}"))
                r = self.game.ask(f"pick {way}") if way else {"ok": False}
                if not r["ok"]:
                    self.game.close()
                    break
                self.work.activity("state")
                done += 1
                self.game.do(f"goto @{at[0]},{at[1]}") if moved else self.notes.at_base()
            if moved:
                self.learning.carry_down(self.CUTS)
        self.game.say(f"butchered {done}")

    def crack_nuts(self):
        """Nuts in the shell feed nobody: twenty at a time are cracked on a large rock or a bench vise."""
        self.notes.trips["anvil"] = anvil = any(self.at_hand(a) for a in self.ANVIL)
        with self.gear.lamp_at_home():
            while anvil and (n := self.at_hand(self.NUTS)) >= 20:
                try:
                    self.crafts.make("Handful of shelled hickory nuts")
                except Stop as e:
                    self.game.say(str(e))
                    break
                if self.at_hand(self.NUTS) >= n:
                    break

    def rock_wanted(self):
        """An anvil for the nuts: one large rock, if none lies at home or is carried."""
        base = self.notes.base_tile()
        return bool(base) and not self.notes.trips.get("anvil") and self.sky.hours(self.game.state()) - self.notes.trips.get("no_rock", -99) > 72 and not any(a in str(names) for a in self.ANVIL for at, names in self.notes.seen.items()
                                      if max(abs(a - b) for a, b in zip(map(int, at.split(",")), base)) <= 2) and \
            "large rock" not in str(self.game.ask("inv large rock").get("inventory"))

    @skill("kitchen")
    def serve(self):
        """Butcher and cook when it pays: fresh meat at once, what keeps only when food or clean water runs short."""
        self.looting.clear_larders()
        self.from_fire()  # what a fight made him leave there
        self.house.home()
        self.notes.at_base()
        self.stray_water()
        self.notes.note_items(self.game.do("look 3"))
        try:
            if self.at_hand("corpse of a " + self.foes.PREY[1:]) or re.search("corpse of a " + self.foes.PREY[1:], str(self.game.ask("inv"))):
                self.butcher()
            self.wilds.throw_out()
            self.crack_nuts()
            self.water.pour_out()
            wet = self.water.glasses(True) + self.water.glasses(False)
            todo = [d for d in self.to_cook() if d[2] not in ("flatbread", "boiled noodles") or wet >= 2]
            lying = str(self.game.ask("look 1 in progress").get("items"))
            if any(f"in progress {d[1]}" in lying for d in self.DISHES) or any(own and (n >= 11 or dish != "flatbread") for n, _raw, dish, own in todo) or todo and self.food_left() < 4 or \
                    self.water.glasses(True) < 2 and (self.water.glasses(False) >= 8 or self.water.half_boiled()) or self.notes.trips.get("hearthless") and self.water.glasses(False) >= 4:
                self.cook()
        except Stop as e:
            self.game.say(f"kitchen: {e}")
            if "no wood" in str(e):  # the same question at once again would end the same way
                self.notes.trips["cook_later"] = self.sky.hours(self.game.state())
            self.game.close()
            self.gear.arm()

    def pantry(self):
        """What the game's own eating menu offers here, in packs inside packs too, as (name, kcal, quench,
        joy, keeps for less than a month), the menu left open; and the kcal eaten today."""
        date = self.game.ask("state").get("date")
        r = self.game.ask("act eat")
        lines = (r.get("text") or []) if r.get("category") == "INVENTORY" else []
        today = int((re.search(r"Today: (\d+) kcal", "\n".join(lines)) or [0, 0])[1])
        if m := re.search(r"Yesterday: (\d+) kcal", "\n".join(lines)):
            self.diet = {"date": date, "today": today, "yesterday": int(m[1]),
                         **{k.lower(): int(n) for k, n in re.findall(r"(Iron|Calcium|Vitamin C): (-?\d+)%", "\n".join(lines))}}
        found, ends, self.brief, self.bulk = [], None, set(), {}
        for line in lines:
            if "CALORIES" in line and "QUENCH" in line:
                heads = [h for h in ("CALORIES", "QUENCH", "JOY/MAX", "HEALTH", "SHELF LIFE", "VOLUME") if h in line]  # empty columns are left out
                ends = [line.index(h) + len(h) for h in heads]
            elif re.match(r"\W*Drugs", line):
                break
            elif ends and re.search(r"[+-]\d", line) and not re.search("rotten|dirty|edible|Can't|tainted", line):
                name = re.split(r"\s{3,}", re.sub(r"^[|\s]*(\w(?=[ ▶]))?[ ▶]*", "", line))[0].strip()
                if among(self.NEVER, name):
                    continue
                cut = dict(zip(heads, (line[a:b] for a, b in zip([len(name)] + ends, ends))))
                kcal, quench, joy = (int((re.search(r"[+-]\d+", cut.get(h, "")) or ["0"])[0]) for h in ("CALORIES", "QUENCH", "JOY/MAX"))
                if re.search(r"hour|\b[1-3] days?\b", cut.get("SHELF LIFE", "")):
                    self.brief.add(name)
                if litres := re.search(r"([\d.]+)L", cut.get("VOLUME", "")):
                    self.bulk[name] = float(litres[1])
                found.append((name, kcal, quench, joy, bool(re.search(r"day|\b[1-4] week", cut.get("SHELF LIFE", "")))))
        self.larder = found
        return found, today, r

    def wholesome(self, name):
        """How much that food is worth for the vitamins today's meals still lack: bacon won every time over forty handfuls
        of mulberries, and the vitamin C stood at nothing."""
        holds = vitamin_table().get(plain_name(name), {})
        return 25 * sum(min(1, 4 * part) for word, part in holds.items() if self.diet.get(word, 100) < 65)

    def consume(self, drink):
        """Eat or drink the best thing at hand; its name, or None."""
        s = self.game.state()  # before the menu opens
        now = self.sky.hours(s)
        thin, light = self.body.thin(s), re.search("underweight|emaciat|skelet", s.get("weight_feeling", ""), re.I)
        found, today, r = self.pantry()
        if s.get("morale", 0) < 5:  # what tastes good lifts the mood, and what is hated presses it down further
            found = [(name, kcal, quench, 2 * joy, soon) for name, kcal, quench, joy, soon in found]
        self.too_full = False
        poor = self.body.ate_little(s)  # the stomach holds so much and no more: a handful of nuts feeds like a pound of berries
        rich = lambda name, kcal: min(15, kcal / max(.01, self.bulk[name]) / 200) if poor and self.bulk.get(name) else 0
        best, spoons, grudged = [], [], []
        glasses = [h for h in self.notes.trips.get("glasses", []) if now - 6 < h <= now]
        parched = re.search("dehydr|parched|very", s["thirst"], re.I)  # seltzer and beer quench as well as water
        dry = re.search("dehydr|parched", s["thirst"], re.I)
        starved = re.search("famish|starv", s["hunger"], re.I)
        for name, kcal, quench, joy, soon in found:
            if re.search(self.TOXIC_RAW, name):
                continue
            strong = bool(re.search(self.body.ALCOHOL, name, re.I))
            if strong and (not self.DRINKS or len(glasses) >= (4 if parched else 1)):  # one glass is a drink, ten are a poison
                continue
            awake = bool(re.search(self.STIMULANT, name, re.I))
            if awake and 0 <= now - self.notes.trips.get("awake", -99) < 8:
                continue
            if drink and quench >= 10:
                raw = bool(re.match(r"water\b", name))  # out of a pond: only when there is nothing else
                if raw and self.water.boiling:
                    continue
                best.append((quench / 5 + joy - 60 * strong - 30 * awake - 20 * raw, name))
            elif drink and dry and 0 < quench < 10 and not strong:  # no drink in the house: ten raw eggs hold most of a glass
                spoons.append((quench, name))
            elif dry and quench < 0 and not starved:  # acorns and crackers take the last water out of him
                continue
            elif not drink and kcal >= (40 if soon else 50) and quench < 40 and not strong:
                best.append((kcal / 25 + joy + 10 * soon + min(quench, 0) / 4 + self.wholesome(name) + rich(name, kcal), name))
            elif not drink and kcal >= 15 and -10 < quench < 40 and joy > (-10 if light else -6) and not strong:  # bitter greens feed too
                spoons.append((kcal / 25 + joy, name))
            elif not drink and kcal >= 15 and -10 < quench < 40 and not strong:
                grudged.append((kcal / 25 + joy, name))
        # hunger comes back sooner than the body needs anything; who is too light needs more, and an empty stomach is no full one
        if not drink and today > (5000 if light else 3500) and not starved:
            self.game.close()
            self.too_full = True
            return None
        if not drink and "eckish" in s["hunger"]:  # who is too light takes sugar too, but no raw flour
            spoons = [a for a in spoons if thin and a[0] > 0 or light and not re.search("flour|starch", a[1])]
        if not drink and "eckish" in s["hunger"] and not (light and poor or self.told):  # one bite calms the stomach, 300 kcal a day do not feed him
            best, grudged = [a for a in best if a[0] > 0], []
        if not drink and s.get("morale", 0) < -20 and not self.told and not re.search("hungry|famish|starv", s["hunger"], re.I):
            best, grudged = [a for a in best if a[0] > 0], []  # seven handfuls of acorns in a row brought the mood to -45
        if drink and best:  # even pond water is worth more than eggs
            spoons = []
        liked = [a for a in best if a[0] > 0]  # then small bites, and last what tastes awful: bitter acorns fill, at a price
        order = [sorted(part, reverse=True) for part in (liked, spoons, [a for a in best if a[0] <= 0] + grudged)]
        names = [name for part in order for _score, name in part]
        for name in names[:4]:
            if r.get("category") != "INVENTORY":
                r = self.game.ask("act eat")
            first = len(self.game.messages)
            if self.game.choose(re.escape(name) + r"(?! \(rotten| \(dirty)", r, take=False) and self.work.activity("act CONFIRM", other="no") and re.search(
                    "You (eat|drink|consume|swallow|take|slurp|chew)", " ".join(self.game.messages[first:])):
                if re.search(self.body.ALCOHOL, name, re.I):
                    self.body.tipsy = self.notes.trips["tipsy"] = now
                    self.notes.trips["glasses"] = glasses + [now]
                    self.notes.trips_file.write_text(json.dumps(self.notes.trips))
                if re.search(self.STIMULANT, name, re.I):
                    self.notes.trips["awake"] = now
                    self.notes.trips_file.write_text(json.dumps(self.notes.trips))
                if drink:
                    self.water.drunk()
                return name
            if self.too_full:
                self.game.close()
                return None
            r = {}  # the game warned of it ("This is disgusting!"): never mind, there is other food
        self.game.close()
        return None

    def larder_told(self, what=""):
        n = self.food_left()
        soon = min(n, self.notes.trips.get("brief", 0))
        return f"{n} portions {what}".strip() + (f" ({soon} of them spoil within three days)" if soon else "")

    def per_pound(self, name, kcal):
        """The kcal in a pound of it: nuts hold five times what stewed berries do."""
        if one := pounds_table().get(plain_name(name)) or pounds_table().get(f"handful {name}".lower()):  # "2.25lbs of acorns"
            return round(kcal / one)
        known = self.notes.trips.setdefault("weighed", {})
        if name not in known:
            told = str(self.game.ask(f"info {name}"))  # may speak of the paper round it: seven pieces of cheese counted for no meal at all
            weight = re.search(r"Weight: ([\d.]+) lbs", told)
            if not weight or not float(weight[1]) or "Category: Containers" in told:
                return 1600
            known[name] = round(kcal / float(weight[1]))
        return known[name]

    def tally(self, found, count):
        """The kcal in what pantry() @p found and he eats gladly, those of it still to be roasted, and those that spoil soon;
        @p count: how many of a thing lie there, where the menu does not tell."""
        total = unroasted = brief = 0
        for name, kcal, _quench, joy, _soon in found:
            raw = bool(re.search(self.UNROASTED, name))
            if kcal < 15 or joy < -2 and not raw or re.search(self.TOXIC_RAW, name) or re.search(self.body.ALCOHOL, name, re.I):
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
            unroasted += (total - before) * raw
            brief += (total - before) * (name in self.brief)
        return total, unroasted, brief

    def food_at_hand(self):
        """Portions of 400 kcal he can eat where he is, packs inside packs too: shut in the den with three army rations
        on his back he had "0 portions of food left", and was asked whether he had to go out for some."""
        found = self.pantry()[0]
        self.game.close()
        return round(self.tally(found, {})[0] / 400)

    def food_left(self):
        """Portions of 400 kcal at home that are eaten gladly, counted from the eating menu when he is there, else as
        last counted: names alone took soy sauce, flowers and a cheese long gone for five meals, and he starved on them.
        The menu reaches one tile: from the step beside the store the full cupboard was "0 portions"."""
        base, s = self.notes.base_tile(), self.game.state()
        now = self.sky.hours(s)
        if not base:
            return 0
        if s["pos"] == [*base] and \
                s.get("category", "DEFAULTMODE") == "DEFAULTMODE" and not 0 <= now - self.notes.trips.get("counted", -99) < .1:
            found = self.pantry()[0]
            self.game.close()
            if (look := self.game.ask("look 1")).get("items") is not None:  # a meal just taken from a heap still counted as there
                self.notes.note_items(look)
            lying = [n.split(" > ")[-1] for at, names in self.notes.seen.items() for n in names
                     if max(abs(a - b) for a, b in zip(map(int, at.split(",")), base)) <= 1]
            count = {m[2].strip(): int(m[1]) for n in lying if (m := re.match(r"(\d+) x ([^(]+)", n))}
            total, unroasted, brief = self.tally(found, count)
            self.notes.trips["counted"], self.notes.trips["portions"], self.notes.trips["unroasted"] = now, round(total / 400), unroasted // 400
            self.notes.trips["brief"] = round(brief / 400)
            self.notes.trips_file.write_text(json.dumps(self.notes.trips))
        return self.notes.trips.get("portions", 0) + int(self.refuge.laid_by()[0] // 400)

    @staticmethod
    def left(hazard, now):
        """What is left of that danger: they wander off with the days, slower where the survivor died."""
        if re.search("turret|searchlight", hazard[4]):
            return hazard[2]
        return hazard[2] / 2 ** (abs(now - hazard[3]) / (96 if hazard[4] == "died here" else 48))

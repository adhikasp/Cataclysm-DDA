"""Too badly hurt to walk about: what he may still do then, and how he gets through it.

Five times he died of an errand nobody had asked for, once of a walk through the dark house for firewood to boil water,
with half his blood gone and soldiers at the wall. No rule of a single errand knows that. So the walks themselves are
fenced here, all of them, and the day has a state for it that comes before everything but breath.
"""
import re
from contextlib import contextmanager

from .machine import State
from .may import ALL, INSIDE, May
from .part import Part
from .skills import skill
from .tables import plain_name


class Refuge(Part):
    """The few rooms he keeps to while he is badly hurt."""

    NEAR, FAR = 4, 12  # steps from the store or the den; the second while he bleeds and needs cloth
    LITRES, MEALS = 1.5, 2  # with less in the den he has to be let out while he can still walk
    LET_OUT = 3  # hours that leave to go out holds
    PRESSED = .1  # until blows at his own door are a question again
    HOLDS, PRESSED_LONG = .5, .5  # a door that stood for so long is not about to break, and is asked about less often
    LULL = 1.5  # hours without blows after which new ones are somebody else's
    ERRAND = .5  # and leave to fetch something from another room

    def start(self):
        self.looking = False
        self.answered = -99  # when it was last decided what to do about blows at the den
        self.refused = None  # why the last walk was not allowed
        self.errand = -99  # when he was last let out of the den for food

    def plight(self, s):
        """What is so bad about him that he must not meet anybody, or None. Each of it passes with rest and water."""
        return ("bleeding" if self.body.bleeding(s) else
                "has lost much blood" if re.search("(moderate|advanced|severe) hypovol", str(s["effects"]), re.I) else
                "badly hurt" if self.body.worst_hp(s) < 2 else
                "in too much pain to get away from anybody" if re.search("severe|intense|unmanag|distress", s["pain"], re.I) else None)

    def pressed(self, s):
        """Whether the door he sits behind is being beaten down right now. By day it once took half a minute from the first blow
        to the last, and he waited on through thirty warnings, rifle slung."""
        return not 0 <= self.sky.hours(s) - self.answered < (self.PRESSED_LONG if self.held(s) >= self.HOLDS else self.PRESSED) and self.beaten(s)

    def held(self, s):
        """For how many hours that door has stood under blows. One held through a night and a morning while he stood ready behind it
        every six minutes, because all he was told is that such a door lasts half a minute: what beat there was too weak for it."""
        now = self.sky.hours(s)
        first, last = self.notes.trips.get("pounded", (now, -99))
        if self.beaten(s):
            if not 0 <= now - last < self.LULL:
                first = now
            self.notes.trips["pounded"] = [first, now]
            return now - first
        return 0

    def beaten(self, s):
        """Whether blows fall on that door, whatever was decided about them. The game names no direction for what he could see
        from where he sits, and from a shut room that is its own door."""
        return self.house.in_den(s) and not self.foes.hostiles(s, 8) and self.foes.hammered(s, 2)[0] >= Hammered.HERE and \
            not self.house.doorless(s)

    def apart(self):
        """The den's tile if it is in another room than the store, so that it needs a stock of its own; or None."""
        den, base = self.notes.den_tile(), self.notes.base_tile()
        return den if den and base and den[2] == base[2] and 1 < max(abs(den[i] - base[i]) for i in (0, 1)) <= 20 else None

    def of_den(self, x, y, z):
        """Whether that tile is where the den's own stock lies. Nobody carries that back to the store."""
        den = self.apart()
        return bool(den) and z == den[2] and max(abs(x - den[0]), abs(y - den[1])) <= 1

    def laid_by(self):
        """What the den holds for the hours he cannot leave it, as (kcal, litres), by what was last seen to lie there."""
        names = [n for at, names in self.notes.seen.items() if self.of_den(*map(int, at.split(","))) for n in names]
        worth = self.notes.trips.get("provisions", {})
        kcal = sum(worth.get(plain_name(n), 0) * int((re.match(r"\W*(\d+) x ", n) or [0, 1])[1]) for n in names if "rotten" not in n)
        self.moist = any(plain_name(n) in self.notes.trips.get("juicy", []) for n in names if "rotten" not in n)
        return kcal, self.water.counted([{"names": names}])

    def take_water_along(self, s):
        """Nobody knows how long that door stays shut: what there is to drink goes in with him, the last glass too. He made five
        litres clean at the store, went behind the door for the groans, and sat there very thirsty for eight hours with 1.2 L six steps off."""
        base = self.notes.base_tile()
        far = max(abs(s["pos"][i] - base[i]) for i in (0, 1)) if self.apart() and s["pos"][2] == base[2] else 99
        if self.house.in_den(s) or self.foes.hostiles(s, 8 if far <= 1 else 20) or far > 8 or self.notes.trips.get("stock", 0) < .25:
            return
        if far > 1 and not (self.walking.steps_to(s, base, 12) and max(abs(self.game.state()["pos"][i] - base[i]) for i in (0, 1)) <= 1):
            return
        self.water.pour_out()
        lacks = self.LITRES - self.water.water_left() + self.water.litres()  # beyond what he has on him and in there
        lying = [n for i in self.game.ask("look 1").get("items", []) for n in i["names"] + i.get("inside", [])]
        took = [name for n, name in self.water.bottles_for(lying, lacks) if self.game.ask(f"take {n} {name}").get("ok")]
        if took:
            self.game.say(f"takes along behind the door: {', '.join(took)}")
            self.water.drunk()  # counted anew: it stands there no longer

    def hidden(self):
        """He has just fled into the den and shut it: whatever leave he had was given before they came. Let out for a meal at
        10:16, he fled from a soldier and a biter at 10:22, and the same leave took him out to them again seven seconds later."""
        if self.house.in_den(self.game.state()):
            self.errand = self.notes.trips["let_out"] = -99
            self.errands.over()

    def kept_in(self, s):
        """The same, where the house is a refuge at all: not on the way, nor with an enemy in the room already."""
        home = self.notes.base_tile()
        if not home or home[2] != s["pos"][2] or self.walking.away(s) or self.errands.chosen or self.foes.hostiles(s, 8):
            return None
        if 0 <= self.sky.hours(s) - self.notes.trips.get("let_out", -99) < self.LET_OUT:
            return None
        return self.plight(s)

    def behind_door(self, s):
        """Why he does not even leave the den, or None: something is about that he neither outruns nor sees from in there.
        Each errand once had to think of that by itself. His supper did, the walk for pills did not, and led him among six."""
        if not self.house.in_den(s) or self.machine.peril or self.foes.hostiles(s, 8):
            return None
        if self.beaten(s):  # no leave, no thirst and no order makes that door a way out: what beats there is met by `Hammered`
            return "something beats at the very door of the den right now"
        if self.errands.chosen:
            return None
        now = self.sky.hours(s)
        if 0 <= now - self.notes.trips.get("let_out", -99) < self.LET_OUT or 0 <= now - self.errand < self.ERRAND:
            return None
        return self.body.why_shut_in(s) if self.foes.stalked(s) else self.open_house(s)

    def open_house(self, s):
        """Why the other rooms are no place for him in the dark or with somebody about, or None: hardly able to walk, and the house
        stands open. Parched in the night of Aug 14 he went to the store every five minutes to look for water that had not been there
        for a day, a shambler came in on the third walk, and each time he had just got back behind his door. At first light it all
        began again, with five of them in sight of the hole."""
        ill, dark = self.plight(s), self.sky.dark(s)
        if not ill or self.body.bleeding(s) or not (dark or self.foes.company(s)) or not self.lodging.gone():  # cloth for a wound cannot wait
            return None
        if re.search("very thirsty|dehydr|parched", s["thirst"], re.I) and self.notes.trips.get("stock", 0) >= .25 or \
                re.search("famish|starv", s["hunger"], re.I) and self.notes.trips.get("portions", 0) > 0:
            return None  # what he needs does stand there
        return f"{ill}, and the house stands open " + ("in the dark" if dark else "with enemies about")

    def fenced(self, line):
        """A walk as it may be done now. @return (the command, None) or (None, why not)"""
        self.refused = None
        at = re.match(r"goto @(-?\d+),(-?\d+)", line)
        if self.looking or not at and not line.startswith("travel"):
            return line, None
        self.looking = True  # the house and the sky may ask the game for something in turn
        try:
            s = self.game.ask("state")  # not state(): that one settles whatever comes, and this is only a question
            shut, why = self.behind_door(s), self.kept_in(s)
        finally:
            self.looking = False
        if shut:
            den, short = self.notes.den_tile(), re.match(r"goto @\S+ (\d+)", line)
            if not at or max(abs(int(at[1]) - den[0]), abs(int(at[2]) - den[1])) - int(short[1] if short else 0) > 1:
                self.refused = f"stays behind the door: {shut}"
                return None, self.refused
        if not why:
            return line, None
        refused = self.refused = f"stays in the house: {why}"
        if not at:
            return None, refused
        self.refused = None
        x, y = int(at[1]), int(at[2])
        safe = [t for t in (self.notes.den_tile(), self.notes.base_tile()) if t and t[2] == s["pos"][2]]
        off = lambda a, b: min(max(abs(a - t[0]), abs(b - t[1])) for t in safe)
        if off(x, y) > (self.FAR if self.body.bleeding(s) else self.NEAR) and off(x, y) >= off(*s["pos"][:2]):
            self.refused = refused
            return None, refused
        return (line if s["outside"] or line.endswith(" indoors") else line + " indoors"), None

    @contextmanager
    def leave(self):
        """Out of the den for this one thing alone: whoever comes back hurt stays in again."""
        before, self.notes.trips["let_out"] = self.notes.trips.get("let_out", -99), self.sky.hours(self.game.state())
        try:
            yield
        finally:
            if self.notes.trips["let_out"] != -99:  # a flight back into the den ended the older leave too
                self.notes.trips["let_out"] = before  # one such thing may be part of another

    def out_for_water(self):
        with self.leave():
            self.water.provide(True)

    BOIL_NEAR, BOIL_CLEAR = 15, 30  # steps to the fire place; metres without an enemy

    def boils(self, s, by_day=False):
        """Steps to his own fire place, if the raw water at home can be boiled there though he is hurt; or None. She once lay with a
        litre left and seven raw ones beside her, the ring with its wood before the door, and was offered only the pond 150 m off. `by_day`: as it will be once it is light."""
        at, store = self.notes.trips.get("hearth"), self.notes.store_tile()
        if not at or not store or not by_day and self.sky.dark(s) or self.foes.hostiles(s, self.BOIL_CLEAR) or self.fire.woodless() or not self.water.worth_boiling():
            return None
        steps = max(abs(at[0] - store[0]), abs(at[1] - store[1]))
        return steps if steps <= self.BOIL_NEAR else None

    def out_to_boil(self):
        with self.leave():
            self.kitchen.cook(told=True)

    @skill("recover_health [HOURS]")
    def sit_out(self, hours=12):
        """Badly hurt: stay in the den until that is over, for so many hours at most."""
        self.machine.run(self.machine.made([Recovering()]), self.sky.hours(self.game.state()) + float(hours))


class Hiding(State):
    """They are after him and he is at home, but not in the den: there first, whatever else is wanted. Behind the front door he once
    went on to the day's questions, counted the water for them, and they came in by the holes in the wall."""
    may = INSIDE
    SEEN, AGAIN = .25, .1  # hours since they were seen; until another try

    def start(self):
        self.tried = -99

    def wanted(self, now):
        den, at = self.notes.den_tile(), now.s["pos"]
        if now.away or not den or den[2] != at[2] or max(abs(den[i] - at[i]) for i in (0, 1)) > 30 or self.house.in_den(now.s) or \
                0 <= now.hours - self.refuge.errand < self.refuge.ERRAND or 0 <= now.hours - self.tried < self.AGAIN and self.combat.swarmed <= self.tried or \
                not self.foes.at_large(now.s, self.SEEN) or \
                any(max(abs(x - den[0]), abs(y - den[1])) <= 2 for x, y in self.house.gaps):  # its door is gone: no hiding place
            return None
        return f"{self.foes.who_is_about()} was seen minutes ago"

    def act(self, now):
        self.tried = now.hours
        if way := self.house.haven(now.s, self.foes.hostiles(now.s, 25)):  # the front door is shut behind him, not only the den's
            self.house.go_in(way[1], way[2], way[0] + 2)
        self.house.to_den()


class Threshold(State):
    """Something lies in a doorway of his house and keeps its door from shutting. It is cleared while it is quiet: when they come it
    takes too long. A dead dog lay in the one of his den, and with two of them behind him he had nine seconds of work before it shut."""
    may = INSIDE
    CLEAR, AGAIN = 20, .25  # metres without an enemy; hours until another try

    def start(self):
        self.tried = -99

    def wanted(self, now):
        if now.away or 0 <= now.hours - self.tried < self.AGAIN or self.foes.hostiles(now.s, self.CLEAR) or self.foes.heard(now.s, 1):
            return None
        return "a door of his own does not shut for what lies in it" if self.house.clogged(now.s) else None

    def act(self, now):
        self.tried = now.hours
        x, y = self.house.clogged(now.s)
        self.game.say(f"--- {now.clock}: clears the doorway @{x},{y}: " + ("shut" if self.house.clear_doorway(x, y) else "it still does not shut"))


class Provisions(State):
    """Food, water and something for pain lie ready in the den before he needs them there. Groans at the wall once kept him in an
    empty one from eleven in the morning to nine at night, hungry and thirsty, ten steps from his own store."""
    may = INSIDE
    CLEAR, AGAIN = 20, 6  # metres without an enemy; hours until another try
    SPARE = 1  # litres that stay at the store for the day

    def start(self):
        self.tried = -99

    def wanted(self, now):
        fresh = 0 <= now.hours - self.refuge.errand < self.refuge.ERRAND  # let out of the den for this very thing
        if now.away or not self.refuge.apart() or 0 <= now.hours - self.tried < (self.refuge.ERRAND if fresh else self.AGAIN) or \
                self.foes.hostiles(now.s, self.CLEAR) or self.body.bleeding(now.s) or not fresh and self.foes.stalked(now.s):
            return None
        food, water = self.short()
        return " and ".join(["no food"] * food + ["no water"] * water) + " in the den" if food or water else None

    def short(self):
        """Whether the den lacks (food, water) that the store can spare: of the last of it nothing is carried about."""
        kcal, litres = self.refuge.laid_by()
        trips, meals = self.notes.trips, self.refuge.MEALS
        water = litres < self.refuge.LITRES and trips.get("stock", 0) >= self.refuge.LITRES + self.SPARE
        # hard cheese and no water in there: two and a half hours later he was parched, with twenty cans of fruit at the store
        self.juice = litres < .5 and not water and not self.refuge.moist
        return (kcal < 400 * meals or self.juice) and trips.get("portions", 0) > meals, water

    def food(self, lying, lacks):
        """What he takes of the food at the store, as [(how many, name, kcal of one)]: what he likes and what keeps, first."""
        count, picks = {}, []
        for n in lying:
            count[plain_name(n)] = count.get(plain_name(n), 0) + int((re.match(r"\W*(\d+) x ", n) or [0, 1])[1])
        found = self.kitchen.pantry()[0]
        self.game.close()
        moist = {e[0] for e in found if e[2] > 0} if self.juice else set()
        self.notes.trips["juicy"] = sorted({plain_name(e[0]) for e in found if e[2] > 0} | set(self.notes.trips.get("juicy", [])))
        if moist:
            lacks = max(lacks, 400)
        for entry in sorted(found, key=lambda e: (e[0] not in moist, e[0] in self.kitchen.brief, e[4], -e[1])):
            name, kcal = plain_name(entry[0]), entry[1]
            total, raw, _brief = self.kitchen.tally([entry], {})
            if lacks <= 0 or name not in count or total < 50 or raw or re.search(r"\([\d.]+m?L\)", entry[0]):
                continue
            one = total if re.match(r"[\d.]+lbs", entry[0]) and count[name] == 1 else kcal
            n = min(count[name], -int(-lacks // one))
            picks.append((n, name, one))
            lacks -= n * one
        return picks

    def act(self, now):
        self.tried = now.hours
        self.notes.at_base()
        s, base, den = self.game.state(), self.notes.base_tile(), self.refuge.apart()
        if max(abs(s["pos"][i] - base[i]) for i in (0, 1)) > 1 or (look := self.game.ask("look 1")).get("items") is None:
            return
        self.notes.note_items(look)
        lying = [n for i in look["items"] for n in i["names"] + i.get("inside", [])]
        (kcal, litres), (food, water) = self.refuge.laid_by(), self.short()
        eats = self.food(lying, 400 * self.refuge.MEALS - kcal) if food else []
        picks = [(n, name) for n, name, _one in eats] + (self.water.bottles_for(lying, self.refuge.LITRES - litres) if water else [])
        if pill := next((p for p in self.body.PILLS if any(p in n for n in lying)), None):
            picks.append((6, pill))
        if any(self.water.TABLET in n for n in lying):  # with these the raw water he carries is drinkable behind the shut door
            picks.append((3, self.water.TABLET))
        if bottle := next((n for n in lying if self.water.EMPTY.search(n.strip())), None):  # the den's own tap or toilet needs one
            picks.append((1, plain_name(bottle)))
        took = [(n, name) for n, name in picks if self.game.ask(f"take {n} {name}").get("ok")]
        if not took or not self.work.undisturbed(f"goto @{den[0]},{den[1]}"):
            return
        for n, name in took:
            self.game.ask(f"drop {n} {name}")
        self.notes.trips.setdefault("provisions", {}).update({name: one for _n, name, one in eats})
        if (look := self.game.ask("look 1")).get("items") is not None:
            self.notes.note_items(look)
        kcal, litres = self.refuge.laid_by()
        self.game.say(f"--- {now.clock}: laid by in the den: " + ", ".join(f"{n} {name}" for n, name in took) + f"; now {kcal:.0f} kcal and {litres:.1f} L lie there")


class Recovering(State):
    """In the den behind shut doors: stop the blood, eat and drink what stands ready, and let time pass in short pieces."""
    lasting = vital = True
    may = May.HOUSE | May.HANDS | May.CRAFT | May.SLEEP
    then = ("Outing",)
    PIECE, AGAIN = 30, 3  # minutes at a time; hours until the same question is asked again, and the stores are counted
    NIGHT = 2  # hours of dark the way to the water needs

    def start(self):
        self.was, self.asked, self.counted, self.short, self.night = None, -99, -99, None, True

    def wanted(self, now):
        return self.refuge.kept_in(now.s)

    def count(self, now):
        """What is about to run out, or None. He once lay here until the last bottle was empty, and had to go out parched."""
        if 0 <= now.hours - self.counted < self.AGAIN or self.foes.stalked(now.s):
            return self.short
        self.counted = now.hours
        self.water.bring_water()
        litres, meals = self.water.water_left(), max(self.kitchen.food_left(), self.kitchen.food_at_hand())
        self.short = " and ".join([f"only {litres:.1f} L of water left"] * (litres < self.refuge.LITRES) +
                                  [f"only {meals} portions of food left"] * (meals < self.refuge.MEALS)) or None
        return self.short

    def crippled(self, s):
        """Why he should not set out yet though it is dark, while enough of the night is left to wait for better. Pain
        takes the strength: fresh from a fight he once stood outside with 112% of what he could carry, at a quarter of his speed."""
        if "parched" in s["thirst"].lower() or (self.sky.daylight(s)[0] - self.sky.clock(s)) % 24 < self.NIGHT:
            return None
        return ("the pain is too bad to walk" if re.search("severe|intense|unmanag", s["pain"], re.I) else
                "he cannot carry what he wears" if self.gear.load(s) > 100 else None)

    def act(self, now):
        s, hp = now.s, sum(self.body.bars(v) for v in now.s["hp"].values())
        self.game.say(f"--- {now.clock}: {self.refuge.plight(s)}, stays in")
        self.body.treat()
        self.water.left_half_done()
        s = self.game.state()
        worse = ("still bleeding" if self.body.bleeding(s) else
                 "worse than half an hour ago" if self.was is not None and hp < self.was else
                 "parched or starving" if re.search("dehydr|parched|starv", s["thirst"] + s["hunger"], re.I) and self.body.lacking else self.count(now))
        # Aug 23: nobody asked before nine, and by then she had drunk all of it raw
        raw = self.refuge.boils(s) if not self.foes.stalked(s) and self.water.drinkable() < 2 else None
        if raw is not None:
            worse = worse or "only raw water to drink"
        self.was = hp
        dry = bool(re.search("dehydr|parched", s["thirst"], re.I))  # from here on no blood comes back
        ready = self.sky.dark(s) and not (dry and self.crippled(s))
        fell, self.night = ready and not self.night, ready  # what had to wait for the dark is asked at once
        if dry and not ready and self.sky.dark(s):
            self.game.say(f"the way to the water waits: {self.crippled(s)}")
        elif worse and (fell or now.hours - self.asked >= self.AGAIN):
            self.asked = now.hours
            options = {"stay": "stay in the den and rest on: until he is dehydrated the lost blood comes back, about an eighth of a grave loss in three hours",
                       "go": f"he may leave the house for {self.refuge.LET_OUT} hours"}
            if dry and not self.night:
                options["stay"] = (f"rest on in the den until dark, {self.sky.daylight(s)[1] - self.sky.clock(s):.0f} hours from now, and ask again then: no blood comes back "
                                   "without water, but thirst kills only after days, and in the dark few see him")
            # by day they see him from 40 m, and he outruns nobody: a few hours of thirst until dark cost less than that
            due = dry and self.sky.dark(s) or "parched" in s["thirst"].lower()
            if self.water.water_known() and (dry or "of water" in worse):
                options["water"] = self.water.trip_words(
                    "fetch water now, straight there and back; weak as he is he outruns nobody, so better rested, and in the dark with night vision: "
                    "by day most see him from 40 m, in the dark from 3")
            if (steps := raw if raw is not None else self.refuge.boils(s) if dry or "of water" in worse else None) is not None:
                options["boil"] = f"boil the raw water that stands at home: {steps} steps to the fire place, an hour or so beside it, nobody in sight"
            answer = self.mind.handback("recovering", f"{self.refuge.plight(s) or 'hurt'}, {worse}", options, self.foes.describe(s, []),
                                        "boil" if "boil" in options else "water" if "water" in options and due else "stay")[0]
            if answer != "stay":
                if answer == "go":
                    self.notes.trips["let_out"] = now.hours
                    return True
                self.counted = -99
                if answer == "boil":
                    if self.machine.hand_over("boil water, hurt as he is", self.refuge.out_to_boil):
                        return True
                elif self.machine.hand_over("fetch water, hurt as he is", self.refuge.out_for_water):
                    return True
        # who waits for the dark to fetch water does not go to bed before it: that night passed in sleep
        self.days.sit_in(self.PIECE, awake=dry and not self.night and (self.sky.clock(s) > 14 or self.sky.dark(s)) and
                         self.water.water_known())


class Hammered(State):
    """Something beats at the den by day. Left alone it went on for hours, its noise drew others, and at dusk six of them stood
    there. One at a time at his own door, rested and in the light, is the better fight, as long as there are rounds for it. And once the door gives way there is no more time to get ready."""
    may = ALL
    alarmed = True
    HERE, THERE = 3, 10  # blows in half an hour: in sight of him, or all of them
    FROM, TO = 7, 18.5
    AGAIN = 1  # hours until it is asked again

    def start(self):
        self.blows, self.pressing = (0, 0), False
        self.stood = 0  # how often in a row he stood ready behind that door and nobody came through

    def lacks(self, s):
        """What the shut door costs him. Three times he was asked about the blows alone and stood ready, very thirsty, six steps from
        the water."""
        bad = [w for w in (s["thirst"], s["hunger"]) if re.search("very thirsty|dehydr|parched|very hungry|famish|starv", w, re.I)]
        kcal, litres = self.refuge.laid_by()
        return (f" He is {' and '.join(bad)}; in here are {litres:.1f} L of clean water and {kcal:.0f} kcal, in the store beyond that door "
                f"{self.notes.trips.get('stock', 0):.1f} L: nobody gets there while the blows last." if bad else "") + (
                f" {self.stood} times in a row he stood ready behind it and nobody came through." if self.stood > 1 else "")

    def wanted(self, now):
        s, self.blows = now.s, (0, 0)
        if self.refuge.pressed(s):
            self.pressing, self.blows = True, self.foes.hammered(s)
            self.lodging.storm(s)
            return "the door of the den is being beaten down"
        self.pressing = False
        if 0 <= now.hours - self.refuge.answered < self.AGAIN or not self.able(now) or self.foes.hostiles(s, 8):
            return None
        here, there = self.blows = self.foes.hammered(s)
        if here < self.HERE and self.noise.unexplained(s):  # no door is opened to that one: first he looks where it is, see `Pounding`
            return None
        return "something beats at the den" if here >= self.HERE or here + there >= self.THERE else None

    def able(self, now):
        """Whether he could open the door to them: in the light, and not hurt."""
        return not now.dark and self.sky.between(now.s, self.FROM, self.TO) and self.house.in_den(now.s) and \
            not self.refuge.plight(now.s) and self.body.worst_hp(now.s) >= 3 and not self.house.doorless(now.s)

    def act(self, now):
        self.refuge.answered = now.hours
        s, (here, there) = now.s, self.blows
        steel = self.gear.steel()
        if self.guns.spent() and not steel and not self.pressing:
            self.game.say(f"{here + there} blows at the house, but the last rounds are in the gun: the door stays shut")
            return
        guns, more = self.guns.at_hand(), self.guns.spare(s["wielding"])
        text = (f"He sits in the den with its one door shut. Blows in the last half hour: {here} at the door or walls of this room, {there} elsewhere at "
                f"the house. Rounds: {', '.join(f'{n} in the {name}' for n, name in guns[:2]) or 'none, only ' + s['wielding']}"
                f"{f', and a magazine with {more[2]}' if more else ''}{f'; for blows the {steel}' if steel else ''}. Head and torso {self.body.worst_hp(s)} of 5 bars, {s['pain'] or 'no pain'}, "
                f"stamina {s['stamina']}. Dark in {self.sky.daylight(s)[1] - self.sky.clock(s):.0f} hours. Who beats there is not seen{self.foes.seen_last(s)}.{self.lacks(s)}")
        options = {
            "answer": "open the door from inside and meet them one at a time in the doorway, in daylight; shut it again when he is hurt or the last magazine is in",
            "stay": "keep the door shut and wait: one alone may lose interest, but its noise goes on drawing others, and by dusk several may stand there"}
        if self.pressing:
            held = self.refuge.held(s)
            text += " The blows fall on the very door he sits behind, NOW" + (
                f", and have for {held:.1f} hours, yet it stands: whoever beats there now is too weak to break it, but does not go away either. "
                "The noise carries far and draws others: a strong one breaks such a door in seconds and is in the room with him, which has no other "
                "way out. As long as it lasts he gets neither food nor water from outside this room." if held >= self.refuge.HOLDS else
                ": such a door has held half a minute.")
            options["ready"] = "weapon in hand, a step back from the door, eyes on it until the blows end or it breaks: whoever comes through is met at once" + (
                "; it ends nothing by itself" if held >= self.refuge.HOLDS else "")
            if self.guns.spent() and not steel or not self.able(now):
                del options["answer"]
        rule = "ready" if self.pressing else "stay"
        if self.pressing and held >= self.refuge.HOLDS and self.stood and "answer" in options:
            rule = "answer"  # he stood ready for it already, in vain: the weak one is the one to meet, before a strong one comes
            options["answer"] += "; that ends the noise while only weak ones are there"
        answer = self.mind.judge("hammering", text, "What does he do about the blows?", options, rule, grave=True)
        self.stood = self.stood + 1 if answer == "ready" else 0
        if answer == "answer":
            self.combat.answer_door()
        elif answer == "ready":
            self.combat.await_door()

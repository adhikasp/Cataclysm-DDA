"""Day after day on its own: what a day is made of, as states in the order of their urgency (see `machine.py`)."""
import re
import traceback

from .air import BadAir, Burning
from .loose import TAKEN_OFF
from .lodging import Untenable
from .machine import Chore, Outing, State
from .may import ALL, HOME, INSIDE, NOTHING, STEPS, WORK, May, told
from .noise import Pounding
from .part import Died, Fenced, Part, Stop
from .refuge import Hammered, Hiding, Provisions, Recovering, Threshold
from .skills import skill

OUTING = (Outing.__name__,)  # who may hand over to it
DRY, PARCHED = re.compile("dehydr|parched", re.I), re.compile("parched", re.I)


class Days(Part):
    """Day after day on its own."""

    def start(self):
        self.in_until, self.all_night = -1e9, False  # how long he stays in, after nothing was worth a trip

    def campaign(self, hours):
        """The states of `day` until that many hours have passed. What no state can solve goes to whoever watches."""
        with self.guard.off_duty():  # who is attacked right now is seen to by the states, and not here
            self.notes.one_horde()
            start = self.sky.hours(self.game.state())
            self.body.better = [start, self.kitchen.food_left()]
        states = self.machine.made(day())
        while True:
            try:
                if not self.notes.store_tile():  # nearly every errand starts and ends there
                    self.machine.run(self.machine.made(newcomer()), start + hours)
                if not self.machine.run(states, start + hours):
                    self.game.say("nothing left to do")
                return
            except Died:
                raise
            except (Stop, LookupError, TypeError, ValueError, AttributeError) as why:  # a gap in the rules, or a mistake in them
                if not self.mind.breaker:
                    raise
                self.machine.unwind()
                if self.game.ask("state").get("category", "DEFAULTMODE") in ("UILIST", "INVENTORY", "DIRECTION"):
                    self.game.close()  # the next step would answer what was left open: that burned the house down once
                way = [f"{f.name}:{f.filename.rsplit('/', 1)[-1]}:{f.lineno}" for f in traceback.extract_tb(why.__traceback__)[2:]]
                self.game.say("came from " + " > ".join(way[-5:]))
                where = "" if isinstance(why, Stop) or not way else " at " + way[-1]
                self.mind.handback("stuck", f"{type(why).__name__}{where}: {why}", {"go": "carry on with the day"},
                                   self.foes.describe(self.game.ask("state"), []))

    @skill("campaign [HOURS]")
    def campaign_skill(self, hours=None):
        """All of it by itself for that long (24): sleep, heal, look after himself, train, hunt what guards the good
        places, and trips to those that are quiet. What is safe or wise the decision model chooses from the facts, and what
        it is unsure of it hands back and waits: see `cdda-agent watch`. With `campaign HOURS alone` it asks nobody."""
        self.campaign(hours or 24)

    @skill("wait [MINUTES]")
    def pass_time(self, minutes=60, den=False, awake=False):
        """Let time pass at home: eat, sleep, train, and get up for whatever attacks."""
        self.body.treat()
        self.machine.run(self.machine.made(rest(minutes, den, awake)), self.sky.hours(self.game.state()) + minutes / 60)

    def sit_in(self, minutes, awake=False):
        """The same, in the safest room; @p awake for what has an hour of its own, and would be slept through."""
        if not self.house.in_den(self.game.state()):
            self.house.to_den()
        self.pass_time(minutes, den=True, awake=awake)

    def get_ready(self):
        """Whatever has to be done before a trip, and the right time for it."""
        if self.machine.run(self.machine.made(ready()), self.sky.hours(self.game.state()) + 24):
            raise Stop("not fit to go out after a whole day")

    def day_report(self, now):
        """Once a day, how the household does."""
        s = now.s
        if self.notes.trips.get("reported") == s["date"]:
            return
        self.notes.trips["reported"] = s["date"]
        self.game.say(f"=== {now.clock}: {self.kitchen.larder_told('of food')}, {self.water.water_left():.1f} L of water, "
                      f"{s.get('weight_feeling', 'weight unknown')}, worst of head and torso {self.body.worst_hp(s)} of 5 bars, {s['pain']}")


def day():
    """What a day is made of, the most urgent first."""
    return [Burning(), BadAir(), Hiding(), Breath(), Outing(), Untenable(), Threshold(), Provisions(), Recovering(), Hammered(), Pounding(), Listening(), Parched(), Undressed(), Leftovers(), Homeless(), Overloaded(), Homeward(), Laden(), Hurt(),
            Hungry(), Chore("progress", NOTHING, lambda me, now: me.body.no_progress(now.s, now.clock)),
            Chore("health", HOME, lambda me, now: me.body.health_watch(now.s, now.clock), then=OUTING),
            Chore("dead weight", INSIDE, lambda me, now: me.gear.dead_weight(now.s)),
            Chore("the kit", INSIDE, lambda me, now: me.inventory.review(now.s)),
            Chore("clothes for the weather", INSIDE, lambda me, now: me.fire.cool_off()),
            Chore("fire watch", NOTHING, lambda me, now: me.game.do("look 14")),  # nobody goes out while the house burns
            Chore("outfit", WORK, lambda me, now: me.crafts.outfit()),
            Chore("care", WORK, lambda me, now: me.care.daily(now.s)),
            Chore("gear", WORK, lambda me, now: me.gear.equip(now.s)),
            Chore("lamp", WORK, lambda me, now: me.gear.try_lamp()),
            Chore("report", NOTHING, lambda me, now: me.days.day_report(now)),
            Chore("people", INSIDE, lambda me, now: me.people.meet(now.s)),
            Chore("water", INSIDE, lambda me, now: me.water.water_low(2), then=OUTING),
            Chore("the hole in the wall", WORK, lambda me, now: me.house.mend(), .5),
            Chore("cooking", WORK, lambda me, now: me.kitchen.serve(), 2),
            Chore("the dead about the house", WORK | May.FIGHT, lambda me, now: None if now.dark or me.body.worst_hp(now.s) < 2 or me.foes.at_large(now.s) else me.combat.pulp(15), 1),
            StayIn(), Errand(), Siege(), Unready(), Trip()]


def newcomer():
    """What comes before any day: without a home there is nowhere to rest, and nothing to come back to."""
    return [Burning(), BadAir(), Outing(), Undressed(), Leftovers(), Homeless()]


def ready():
    """What comes before a single trip that was asked for."""
    return [Burning(), BadAir(), Hiding(), Breath(), Outing(), Threshold(), Provisions(), Recovering(), Undressed(), Leftovers(), Overloaded(), Homeward(), Laden(), Hurt(), Hungry(),
            Chore("water", INSIDE, lambda me, now: me.water.water_low(), 2, OUTING),
            Chore("cooking", WORK, lambda me, now: me.kitchen.serve(), 2), Unready()]


def rest(minutes, den=False, awake=False):
    """What an hour at home is made of."""
    return [Burning(), BadAir(), Undressed(), Needs()] + [Tired()] * (not awake) + [Chore("clothes for the weather", INSIDE, lambda me, now: me.fire.cool_off())] + \
        ([Train()] if minutes >= 60 else []) + [InDen()] * den + [Wait(minutes)]


class Breath(State):
    """Whoever is winded drops his weapon, finds every load too heavy, and is caught while he changes his clothes."""
    may = INSIDE
    vital = True

    def wanted(self, now):
        return "out of breath" if not now.away and self.body.bars(now.s["stamina"]) < 3.5 else None

    def act(self, now):
        self.body.get_breath(now.s, now.clock)


class Homeless(State):
    """The first hours of a new character, or of one whose home is given up."""
    may = ALL
    lasting = True

    def wanted(self, now):
        return None if self.notes.store_tile() else "no home yet"

    def act(self, now):
        if self.body.bleeding(now.s):
            self.body.treat()
        self.lodging.find_home()


class Listening(State):
    """Dry, behind the shut door of his den, and somebody was heard minutes ago. He opened it for water in the very minute in which
    moans had woken him, with the better part of a day left until thirst does harm, and eight of them came to that door."""
    may = May.HOUSE | May.HANDS | May.CRAFT | May.SLEEP
    then = OUTING
    HUSH = 1  # hours he keeps still before it is thought over again

    def start(self):
        self.asked = -99

    def wanted(self, now):
        return "dry, but somebody is about" if PARCHED.search(now.s["thirst"]) is None and DRY.search(now.s["thirst"]) and \
            now.hours >= self.notes.trips.get("water_light", -99) and not 0 <= now.hours - self.asked < self.HUSH and \
            self.water.water_left() < .5 and self.house.in_den(now.s) and self.foes.heard(now.s) else None

    def act(self, now):
        s, self.asked = now.s, now.hours
        since, until = self.notes.trips.get("hush", [-99, -99])  # when he began to keep still, and until when
        waited = now.hours - since if 0 <= now.hours - until < self.HUSH else 0
        last = "; ".join(dict.fromkeys(self.foes.told(s, 10)[-4:]))
        answer = self.mind.judge(
            "hush", f"He sits behind the shut door of his den, {s['thirst']}, and has no clean water. Thirst does harm by itself only once he is 'Parched', "
            f"most of a day after he became dehydrated; until then he is slower and weaker. In the last ten minutes he heard: {last}. Who it is he does not see"
            f"{self.foes.seen_last(s)}. Head and torso {self.body.worst_hp(s)} of 5 bars, {s['pain'] or 'no pain'}, stamina {s['stamina']}. Dark in "
            f"{(self.sky.daylight(s)[1] - self.sky.clock(s)) % 24:.0f} hours." + (f" He has kept still for {waited:.0f} hours because of it." if waited >= 1 else ""),
            "Does he open the den now to go for water?",
            {"listen": "keep still behind the shut door for an hour and think it over then: what does not know of him mostly wanders off",
             "go": "open the door and go for water now, past whoever makes that noise"}, "listen", grave=True)
        if answer == "listen":
            self.notes.trips |= {"hush": [now.hours - waited, now.hours + self.HUSH], "water_light": now.hours + self.HUSH}
            self.game.say(f"--- {now.clock}: heard them minutes ago: keeps still, water later")
            self.days.sit_in(60 * self.HUSH)


class Parched(State):
    """Before all else: nobody heals without water."""
    may = NOTHING
    then = OUTING

    def wanted(self, now):
        settled = not PARCHED.search(now.s["thirst"]) and now.hours < self.notes.trips.get("water_light", -99)
        return "no water" if DRY.search(now.s["thirst"]) and self.water.water_left() < .5 and not settled and \
            now.hours - self.notes.trips.get("dry_trip", -99) > 2 and self.notes.store_tile() else None

    def act(self, now):
        self.notes.trips["dry_trip"] = now.hours
        self.game.say(f"--- {now.clock}: water first")
        self.water.provide()


class Undressed(State):
    """What he took off for a while, and was kept from putting on again."""
    may = STEPS

    def wanted(self, now):
        e = self.loose.near(now.s, (TAKEN_OFF,))
        return self.loose.told(e) if e else None

    def act(self, now):
        self.loose.settle(self.loose.near(now.s, (TAKEN_OFF,)))


class Leftovers(State):
    """Anything of his that lies near, once nobody is about."""
    may = STEPS

    def wanted(self, now):
        e = self.loose.near(now.s)
        # nor back to where those stand that he has just run from
        return self.loose.told(e) if e and not self.foes.hostiles(now.s, 15) and not self.combat.lurks_at(now.s, *e["at"][:2]) else None

    def act(self, now):
        e = self.loose.near(now.s)
        self.game.say(f"--- {now.clock}: back for what was {self.loose.told(e)}")
        self.loose.settle(e)


class NightEyes(State):
    """Out in the dark with the goggles in a pouch, or with their battery running by day."""
    may = May.HANDS

    def wanted(self, now):
        if not now.away or self.gear.sees_by_night(now.s) or self.foes.hostiles(now.s, 5):
            return None
        return "the goggles are to be " + ("on" if now.dark else "off")

    def act(self, now):
        self.gear.eyes_right(now.s)


def table():
    """Every state and what may be done from it, as it stands in README.md."""
    seen, rows = set(), ["| State | May | Hands over to |", "|---|---|---|"]
    for state in [Homeless(), *day(), *before_a_step(), *rest(60, True)]:
        if state.name not in seen:
            seen.add(state.name)
            rows.append(f"| {state.name} | {told(state.may)} | {', '.join(state.then)} |")
    return "\n".join(rows)


def before_a_step():
    """What comes before the next leg of any walk out there. The day's own states do not run on a walk: a fight on the way
    was cut short, he walked home, and the pack with the rifle that he had put down for it stayed where it was."""
    return [Burning(), BadAir(), Undressed(), Leftovers(), NightEyes()]


class Overloaded(State):
    """More on his back than he can carry: every step costs breath, and there is none left for a fight on the way."""
    may = STEPS

    def wanted(self, now):
        load = self.gear.load(now.s)
        return f"carrying {load}% of what he can" if load > 100 and now.away and not self.foes.hostiles(now.s, 15) else None

    def act(self, now):
        self.inventory.unburden()


class Homeward(State):
    """Whatever kept him out there is over, or was broken off."""
    may = STEPS | May.BACK | May.CRAFT
    vital = True

    def wanted(self, now):
        return "away from home" if now.away else None

    def act(self, now):
        self.body.treat()
        self.house.home()


class Laden(State):
    """Home with what was found out there, whichever way that trip ended: it is put away before anything is begun."""
    may = May.YARD | May.HANDS
    MUCH = 75  # percent of what he can carry

    def wanted(self, now):
        load = self.gear.load(now.s)
        if now.away or self.foes.hostiles(now.s, 15):
            return None
        return f"carrying {load}%" if load >= self.MUCH else None if self.loose.unpacked else "the last load is not put away yet"

    def act(self, now):
        if self.notes.den_tile() and self.foes.stalked(now.s):
            raise Fenced(f"the bags wait: {self.foes.who_is_about()} was near")
        self.gear.stash()


class Hurt(State):
    """Nothing heals him but time, and nobody in that state does well at anything else."""
    may = HOME
    then = OUTING
    lasting = vital = True
    BAD_PAIN = "severe|intense|unmanage"

    def wanted(self, now):
        s, bad = now.s, self.body.unfit(now.s)
        if bad == "in pain" and not self.sky.dark(s, -1) and not re.search(self.BAD_PAIN, s["pain"], re.I) and \
                self.body.worst_hp(s) >= 3 and self.kitchen.food_left() < 2:
            return None  # bruises hurt for days: with an empty store, whether to go in pain is a question and not a rule
        return bad

    def act(self, now):
        s = now.s
        self.game.say(f"--- {now.clock}: resting, {self.body.unfit(s)}")
        dry = re.search("dehydr|parched", s["thirst"], re.I)
        lame = any("leg" in k and self.body.bars(v) < 1.5 for k, v in s["hp"].items())
        if dry or self.sky.out_hours(s) and not lame and not re.search(self.BAD_PAIN, s["pain"], re.I) \
                and "Depressants" not in str(s["effects"]):  # who limps out there does not come back
            self.water.water_low()
        self.days.sit_in(120)


class Hungry(State):
    """Nobody decides or walks well on an empty stomach."""
    may = WORK
    then = OUTING

    def wanted(self, now):
        if now.hours < self.kitchen.full_until:
            return None
        return "hungry or thirsty" if re.search("hungry|famish|starv|thirst|parched", now.s["hunger"] + now.s["thirst"], re.I) else None

    def act(self, now):
        self.body.needs()


class StayIn(State):
    """Nothing out there was worth it: the same question is not asked again within the minute."""
    may = HOME
    then = OUTING
    lasting = True

    def wanted(self, now):
        days = self.days
        days.all_night = days.all_night and now.dark
        return "nothing worth a trip" if now.hours < days.in_until or days.all_night else None

    def act(self, now):
        self.days.sit_in(120)


class Errand(State):
    """By day: what was seen is fetched, what grows is picked, or a quiet house near by is searched."""
    may = ALL
    lasting = True

    def wanted(self, now):
        s = now.s
        if self.sky.dark(s, -1) or self.sky.dusk() and self.sky.clock(s) >= self.sky.at(s, 17) or self.errands.thought_over(now.hours) or self.places.storm(s):
            return None
        return "daylight" if not self.sky.out_hours(s) or self.places.unready(s) else None  # else it is the time for real trips

    def act(self, now):
        if self.errands.errand(now.s):
            self.notes.keep_save()


class Siege(State):
    """By day, hale and with bandages: thin out what blocks the ways, from inside the door."""
    may = ALL

    def wanted(self, now):
        s, clock = now.s, self.sky.clock(now.s)
        self.slot = f"{s['date']}{int(clock) // 2}"
        return "they roam near by" if self.sky.between(now.s, 7, 18.5) and not self.sky.out_hours(s) and self.notes.trips.get("siege", [""])[0] != self.slot and \
            self.body.worst_hp(s) >= 4 and self.body.bars(s["stamina"]) >= 4 and not self.places.sore(s) and \
            "storm" not in str(s.get("weather")).lower() and self.body.carried_bandages() else None

    def act(self, now):
        self.notes.trips["siege"] = [self.slot]
        if not self.combat.thin_out():
            self.combat.siege()


class Unready(State):
    """A trip wants a whole and rested survivor, and the right time of the day."""
    may = HOME
    then = OUTING
    lasting = True

    def wanted(self, now):
        return self.places.unready(now.s)

    def act(self, now):
        if self.places.unready(now.s) == "tired":
            self.body.sleep()
        else:
            self.days.sit_in(60)


class Trip(State):
    """Out to where there is most to win for the danger."""
    may = ALL
    lasting = True

    def wanted(self, now):
        return "the time for trips" if self.mind.breaker or self.places.options() else None

    def act(self, now):
        try:
            self.errands.go_out(now.s)
            self.notes.keep_save()
            return True  # a walk that was over at once (no tree near enough) is no reason to end the day
        except Stop as why:
            if "worth a trip" not in str(why):
                raise
            self.game.say(f"{why}: staying in")
            self.days.in_until, self.days.all_night = now.hours + 2, True
            return True  # no time has passed, and yet there is something to do: to stay in


class Needs(State):
    """Hunger and thirst, a little sooner than in the day's work: there is nothing else to do."""
    may = WORK
    then = OUTING

    def wanted(self, now):
        return "a look every half hour" if now.hours >= self.due else None

    def start(self):
        self.due = -1e9

    def act(self, now):
        self.due = now.hours + .5
        self.body.needs()


class Tired(State):
    """Sleep heals more than waiting."""
    may = INSIDE | May.SLEEP
    then = OUTING
    lasting = True

    def wanted(self, now):
        dry = self.water.stock is not None and self.water.stock < .5 and not now.dark  # a day slept away, and he wakes parched
        return now.s["tiredness"] if re.search("exhaust" if dry else "dead|exhaust" if self.body.napped(now.s) else "tired|exhaust", now.s["tiredness"], re.I) else None

    def act(self, now):
        self.water.before_bed(now.s)
        self.body.sleep()


class Train(State):
    """Time at home makes him better at something."""
    may = WORK
    lasting = True

    def wanted(self, now):
        return "free time"

    def act(self, now):
        self.learning.train()
        self.notes.at_base()  # the light to work by may have been upstairs


class InDen(State):
    """Back to the safest room after every meal, its door shut: the hours are not waited out in the kitchen."""
    may = INSIDE
    vital = True

    def start(self):
        self.tried = -99

    def wanted(self, now):
        den = self.notes.den_tile()
        return "back to the den" if den and den[2] == now.s["pos"][2] and not now.away and not self.house.in_den(now.s) and \
            now.hours - self.tried >= .4 else None

    def act(self, now):
        self.tried = now.hours
        self.house.to_den()


class Wait(State):
    """Nothing but time will do."""
    may = INSIDE
    lasting = vital = True

    def __init__(self, minutes):
        self.minutes = minutes

    def wanted(self, now):
        return "nothing else to do"

    def act(self, now):
        self.work.wait(60 if self.minutes >= 60 else 30)
        return self.sky.hours(self.game.state()) > now.hours  # seconds are time too: blows at the wall break an hour into such pieces

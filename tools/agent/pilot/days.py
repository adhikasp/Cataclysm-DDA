"""Day after day on its own."""
import re
import traceback

from .part import Died, Part, Stop
from .skills import skill


class Days(Part):
    """Day after day on its own."""

    def start(self):
        self.missing = ""  # what the last piece of work lacked

    def activity(self, line, other="stop", until="DEFAULTMODE"):
        """Do something long, going on through its questions unless an enemy is close. It is done when @p until is shown.
        Any other question is left to the caller, or refused with other="no"."""
        for _ in range(4):
            self.disturbed = False
            done = self.long_work(line, other, until)
            if done or not self.disturbed or not re.match("wear |takeoff |use in progress ", line):
                break
        return done

    def long_work(self, line, other, until):
        self.body.in_need = self.kitchen.too_full = False
        self.missing = ""
        r, no_vessel = self.game.ask(line), False
        for _ in range(60):
            self.game.messages += r.get("messages", [])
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
                    r = self.game.ask(f"pick {choice}")
                    if r["ok"]:
                        break
                else:
                    if "Use which" in asked:
                        r = self.game.ask("pick 0")
                        continue
                    if other == "stop" and "hat to do with" in str(r.get("menu", "")):
                        raise Stop("the game asks where to put it, see `state`")
                    self.game.ask("act QUIT")
                    return False
            elif where == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
                # the reply to a question holds no creatures, and what attacks in the dark is not in sight
                if re.search("hurt|attack|bite|grab", self.game.question(r), re.I) or \
                        self.guard.threats(self.game.ask("state")):
                    self.game.ask("act YES")
                    self.disturbed = True
                    self.guard.settle(line, {**self.game.ask("state"), "stopped": "you were hurt"})
                    return False
                if "before going on" in self.game.question(r):
                    self.game.ask("act YES")
                    self.body.in_need = True
                    return False
                if self.house.storm_at_work():
                    self.game.ask("act YES")
                    return False
                # never IGNORE: it silences this kind of warning, attacks too, until the activity ends
                r = self.game.ask("act NO")
            elif where == "POPUP_WAIT":  # why it cannot go on
                text = " ".join((r.get("windows") or [{}])[-1].get("lines", []))
                r = self.game.ask("act ANY_INPUT")
                no_vessel |= "suitable container" in text
                if "don't have the required" in text:
                    raise Stop(re.sub(r"\s+", " ", text).strip())
            elif where == "YESNO" and re.search("Stop (waiting|resting)", self.game.question(r)):  # tired: go to bed
                self.game.ask("act YES")
                return False
            elif where == "YESNO" and "Stop practicing" in self.game.question(r):  # the next level is another lesson, with a fresh mind
                r = self.game.ask("act YES")
            elif where == "YESNO" and "Keep practicing" in self.game.question(r):  # one lesson at a time, or hours go by with a tired mind
                r = self.game.ask("act NO")
            elif where == "YESNO" and "continue crafting" in self.game.question(r):  # at hand, or it would not ask
                r = self.game.ask("act YES")
            elif where == "YESNO" and "Really step into" in self.game.question(r):
                r = self.game.step_into(r)
            elif where == "INVENTORY" and re.search(r"Pour .* into", str(lines := self.game.ask("screen").get("text"))):
                r = self.water.pour(lines)
            elif other == "no" and where == "INVENTORY":  # eaten, and back in the menu
                self.game.close()
                return True
            elif other == "no":
                self.kitchen.too_full = "full already" in self.game.question(r)
                if not self.game.ask("act NO")["ok"]:
                    self.game.ask("act QUIT")
                return False
            else:
                self.game.check_alive()
                raise Stop(f"the game asks something ({where}), see `state`")
        return False

    def undisturbed(self, line, times=8, again=None):
        """An activity that is taken up again after each fight, with another command if given."""
        for _ in range(times):
            if self.activity(line):
                return True
            if self.house.sheltering:
                return False
            line = again or line
            if self.body.in_need:
                self.body.needs()
        return False

    def campaign(self, hours):
        """Days on its own: sleep, heal, go to quiet places, and thin out what guards the others."""
        if not self.notes.base_file.exists():  # nearly every errand starts and ends there
            raise Stop("no base yet: stand in the house to live in, beside what holds a fire, and call `auto base`; then `auto den`"
                       " in a room with a door and no window, and `auto door @X,Y` for each door to the outside")
        self.notes.one_horde()
        end = self.sky.hours(self.game.state()) + hours
        self.body.better = [self.sky.hours(self.game.state()), self.kitchen.food_left()]
        while self.sky.hours(self.game.state()) < end:
            try:
                if self.campaign_step() is False:
                    return
            except Died:
                raise
            except (Stop, LookupError, TypeError, ValueError, AttributeError) as why:  # a gap in the rules, or a mistake in them
                if not self.mind.breaker:
                    raise
                if self.game.ask("state").get("category", "DEFAULTMODE") in ("UILIST", "INVENTORY", "DIRECTION"):
                    self.game.close()  # the next step would answer what was left open: that burned the house down once
                way = [f"{f.name}:{f.lineno}" for f in traceback.extract_tb(why.__traceback__)[2:]]
                self.game.say("came from " + " > ".join(way[-5:]))
                where = "" if isinstance(why, Stop) else " at line " + way[-1].split(":")[1] if way else ""
                self.mind.handback("stuck", f"{type(why).__name__}{where}: {why}", {"go": "carry on with the day"},
                              self.foes.describe(self.game.state(), []))

    def campaign_step(self):
        """One rest, errand or trip; False when there is nothing left to do."""
        s = self.game.state()
        clock = f"{s['date'].split(', ')[-1]} {s['time']}"
        self.body.no_progress(s, clock)
        self.body.health_watch(s, clock)
        self.body.get_breath(s, clock)
        self.gear.dead_weight(s)
        self.fire.cool_off()
        s = self.game.state()
        if re.search("dehydr|parched", s["thirst"], re.I) and self.water.water_left() < .5 and \
                self.sky.hours(s) - self.notes.trips.get("dry_trip", -99) > 2:  # before all else: nobody heals without water
            self.notes.trips["dry_trip"] = self.sky.hours(s)
            self.game.say(f"--- {clock}: water first")
            self.water.provide()
            return None
        bad = self.body.unfit(s)  # bruises hurt for days: with an empty store, whether to go in pain is a question and not a rule
        if bad and self.body.worst_hp(s) >= 3 and not (bad == "in pain" and self.kitchen.food_left() < 2 and not self.sky.dark(s, -1) and
                                                  not re.search("severe|intense|unmanage", s["pain"], re.I)):
            self.game.say(f"--- {clock}: resting, {bad}")
            dry = re.search("dehydr|parched", s["thirst"], re.I)
            lame = any("leg" in k and self.body.bars(v) < 1.5 for k, v in s["hp"].items())
            if dry or self.sky.out_hours(s) and not lame and not re.search("severe|intense|unmanage", s["pain"], re.I) \
                    and "Depressants" not in str(s["effects"]):  # who limps out there does not come back
                self.water.water_low()
            if not self.house.in_den(self.game.state()):
                self.house.to_den()
            self.pass_time(120)
            return None
        self.game.do("look 14")  # for the fire watch: nobody goes out while the house burns
        if not self.walking.away(s) and re.search("hungry|famish|starv|thirst|parched", s["hunger"] + s["thirst"], re.I):
            self.body.needs()  # nobody decides or walks well on an empty stomach
            s = self.game.state()
        self.crafts.outfit()
        self.care.daily(s)
        if self.gear.equip(self.game.state()):
            return None
        if self.gear.no_lamp and not self.walking.away(s) and "flashlight (off)" in str(self.game.ask("inv flashlight").get("inventory", [])):
            self.gear.flashlight(True)  # one that was brought home since may shine
            self.gear.flashlight(False)
            if not self.gear.no_lamp:
                self.game.say("there is a working lamp again")
        self.day_report(s, clock)
        self.people.meet(self.game.state())
        self.water.water_low(2)
        if not self.sky.dark(s, -1) and not (self.sky.dusk() and self.sky.clock(s) >= 17) and self.errands.errand(s, clock):
            self.notes.keep_save()
            return None
        if not self.mind.breaker and not self.places.options():
            self.game.say(f"--- {clock}: nothing left on the map within reach")
            return False
        try:
            self.errands.trip()
        except Died:
            raise
        except Stop as why:
            if "worth a trip" not in str(why):
                raise
            self.game.say(f"{why}: staying in")
            self.house.to_den()
            self.pass_time(120)  # by day too, or the same question comes back within the minute
            while self.sky.dark(self.game.state()):
                self.pass_time(120)
        self.notes.keep_save()
        return None

    def day_report(self, s, clock):
        """Once a day, how the household does."""
        if self.notes.trips.get("reported") == s["date"]:
            return
        self.notes.trips["reported"] = s["date"]
        self.game.say(f"=== {clock}: {self.kitchen.larder_told('of food')}, {self.water.water_left():.1f} L of water, "
                 f"{s.get('weight_feeling', 'weight unknown')}, worst of head and torso {self.body.worst_hp(s)} of 5 bars, {s['pain']}")

    @skill("wait [MINUTES]")
    def pass_time(self, minutes=60):
        """Let time pass, getting up for whatever attacks."""
        end = self.sky.hours(self.game.state()) + minutes / 60
        self.body.treat()
        while self.sky.hours(s := self.game.state()) < end:
            if self.foes.hostiles(s, 8) and self.combat.fight(8) != "alone":
                self.combat.pulp(8)  # or it gets up again, in the house
                continue
            self.body.needs()
            dry = self.water.stock is not None and self.water.stock < .5 and not self.sky.dark(s)  # a day slept away, and he wakes parched
            if re.search("exhaust" if dry else "tired|exhaust", s["tiredness"], re.I):  # sleep heals more than waiting
                self.body.sleep()
                continue
            self.fire.cool_off()
            if minutes >= 60:
                learned = self.learning.train()
                self.notes.at_base()  # the light to work by may have been upstairs
                if learned:
                    continue
            self.game.ask("act wait")
            self.game.ask("pick Wait a while")
            if not self.activity("pick 1 hour" if minutes >= 60 else "pick 30 minutes"):
                self.game.do("act pause 30")

    @skill("campaign [HOURS]")
    def campaign_skill(self, hours=None):
        """All of it by itself for that long (24): sleep, heal, look after himself, train, hunt what guards the good
        places, and trips to those that are quiet. What is safe or wise the decision model chooses from the facts, and what
        it is unsure of it hands back and waits: see `cdda-agent watch`. With `campaign HOURS alone` it asks nobody."""
        self.campaign(hours or 24)

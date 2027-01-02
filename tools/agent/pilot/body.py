"""The survivor's own state: wounds, breath, pain, sleep."""
import re
from datetime import datetime

from .part import Died, Part, Stop
from .skills import skill
from .tables import DRINK, FOOD


class Body(Part):
    """The survivor's own state: wounds, breath, pain, sleep."""

    TOO_MANY = 1.2  # times our strength; travelling on is not worth it then
    TOO_SORE = "distress|unmanag|severe|intense"
    BAD_PAIN = "moderate|distract|distress|unmanage|intense|severe"
    # what goes wrong over days, each with the words for it from bad to worse
    AILING = [("weight", r"(underweight)|(emaciated)|(skeletal)"),
              ("blood loss", r"(mild hypovol)|(moderate hypovol)|(advanced hypovol)|(severe hypovol)"),
              ("anemia", r"(early anemia)|((?<!early )(?<!severe )anemia)|(severe anemia)"),
              ("iron", r"(early iron def)|((?<!early )(?<!acute )iron def)|(acute iron def)"),
              ("scurvy", r"(early scurvy)|((?<!early )(?<!bad )scurvy)|(bad scurvy)"),
              ("calcium", r"(early hypocalc)|((?<!early )hypocalc)"),
              ("infection", r"(bite \()|((?<!dis)infected)|(septic)")]
    VITAMINS = ["iron", "calcium", "vitamin c"]  # as the eating menu calls them
    PILLS = ["naproxen", "ibuprofen", "aspirin", "acetaminophen", "codeine", "tramadol"]
    ALCOHOL = r"wine|stout|pilsner|\bale\b|lager|beer|seltzer|hobo|vodka|whisk|\brum\b|\bgin\b|sunrise|alcohol|brandy|tequila|liquor|cocktail"

    def start(self):
        self.sore = ""  # the pain the survivor set out with
        self.festers = False  # a bite was found that could not be cleaned
        self.begged = -99  # when help was last asked for against thirst or hunger
        self.better = None  # [hour, portions]: when food, health or weight last got better
        self.in_need = False  # the last long activity stopped for food, drink or sleep
        self.lacking = set()  # needs already reported as unmet
        self.no_bandages = -99  # when the cloth for them was last found wanting
        self.soapless = -99  # the hour when soap could last not be made
        self.treating = False
        self.visited = set()

    @staticmethod
    def bars(text):
        return sum({"|": 1, "\\": .5}.get(ch, 0) for ch in text)

    def worst_hp(self, s):
        return min(self.bars(s["hp"][k]) for k in ("torso", "head") if k in s["hp"])

    def worst_limb(self, s):
        return min((self.bars(v) for k, v in s["hp"].items() if k not in ("torso", "head")), default=5)

    def unfit(self, s):
        """Why the survivor should not go on, or None."""
        broken = [k for k, v in s["hp"].items() if self.bars(v) == 0]
        return ("a portal storm outside" if "portal storm" in str(s.get("weather")).lower() and not s["outside"] else
                "broken " + ", ".join(broken) if broken else
                "badly hurt" if self.worst_hp(s) < 2.5 else
                # without a home there is nothing to turn back to, and a weapon only lies further on
                "no weapon" if s["wielding"] == "nothing" and not self.gear.arm() and self.notes.store_tile() else
                "infected" if re.search(r"(?<!Dis)Infected|Septic", str(s["effects"])) else
                "bleeding" if self.bleeding(s) or "hypovol" in str(s["effects"]).lower() and
                not re.search("dehydr|parched", s["thirst"], re.I) else  # lost blood comes back with water alone
                # bruises hurt for days: who chose the trip saw the pain
                "in pain" if re.search("unmanag|severe|intense" if self.walking.away(s) or self.errands.chosen else self.TOO_SORE, s["pain"], re.I) else
                "bitten, with nothing to clean it" if self.festers and "Bite (" in str(s["effects"]) and self.walking.away(s) else None)

    def sore_abroad(self, s):
        """Hurt enough on the way out that the next fight starts badly: the way on is for another day.
        Not for one without a home: there is nothing to turn back to, and a door to shut lies further on."""
        return "pain has grown on the way out" if self.notes.base_tile() and not self.water.desperate and self.walking.away(s) and not re.search(self.TOO_SORE, self.sore, re.I) and \
            re.search(("" if "distract" in self.sore.lower() else "distract|") + self.TOO_SORE, s["pain"], re.I) else None

    @staticmethod
    def bleeding(s):
        return [w for w in s.get("wounds", []) if w.get("bleeding")]

    @skill("treat")
    def treat(self):
        """Stop the bleeding, then clean and bandage the other wounds, with what is at hand."""
        if self.treating:  # making bandages may lead to a fight, and that back to here
            return
        self.treating = True
        failed, tied = set(), set()
        cleaned = eased = False
        try:
            for _ in range(20):
                s = self.game.state()
                todo = sorted((w for w in s["wounds"] if w["can_treat"] and w["part"] not in failed),
                              key=lambda w: (not w.get("bleeding"), w["part"] not in ("torso", "head")))
                if not cleaned and not (todo and todo[0].get("bleeding")):  # blood first, a bite can wait for that
                    cleaned = True
                    self.disinfect()
                    continue
                if todo and not todo[0].get("bleeding") and self.water.glasses(True) < 8 and (
                        s["thirst"].strip() or self.water.glasses(True) + self.water.glasses(False) < 12):  # not thirsty now, but in three hours
                    self.game.say("the clean water left is for drinking, not for scratches")  # a wound takes one to three glasses
                    return
                if not todo or self.foes.hostiles(s, 3 if todo[0].get("bleeding") else 6):  # blood does not wait for an empty room
                    return
                part, bleeds = todo[0]["part"], bool(todo[0].get("bleeding"))
                if bleeds and not eased and int(re.sub(r"\D", "", s["carry"]) or 0) >= 85:  # with the blood goes the strength: over the limit he falls each turn
                    self.gear.lighten()
                eased = True
                if bleeds and part not in ("torso", "head") and part not in tied:
                    tied.add(part)
                    self.tie_off(part)
                r = self.game.ask(f"treat {part}")
                can = [re.sub(r"^>? *\d+: | \(x\d+\)$", "", e.strip()) for e in r.get("menu", {}).get("entries", [])
                       if "(disabled)" not in e]
                best = next((e for word in (("emergency bandage", "staunch") + ("pressure",) * ("bandages" in failed) if bleeds else ("bandage ", "")) for e in can
                             if word in e.lower()), None)
                if best:
                    if self.work.activity(f"pick {best}"):
                        still = bleeds and any(w["part"] == part for w in self.bleeding(self.game.state()))
                        self.game.say(f"{'still bleeding' if still else 'treated'} {part}: {best}")
                    continue
                self.game.ask("act QUIT")
                if not bleeds and self.house.in_den(s) and self.foes.stalked(s):  # what is missing stands outside of the door
                    failed.add(part)
                    continue
                unclean = re.search(r"Clean .*?(?:\(x(\d+)\))?  ?\(disabled\)", str(r.get("menu", {}).get("entries")))
                hour = self.sky.hours(s)
                if unclean and not bleeds and (part, "soap") not in failed and not 0 <= hour - self.soapless < 6 and \
                        self.water.litres(6) >= 2.5 and re.search(r"\bbandage", str(self.game.ask("inv"))):  # two portions a wound
                    failed.add((part, "soap"))
                    try:
                        self.water.vessel()
                        for much in dict.fromkeys((2 * min(4, int(unclean[1] or 1)), 2, 1)):
                            try:
                                self.crafts.make(f"{much} soapy water")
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
                        self.game.say(f"no soapy water: {e}")
                        self.soapless = hour  # tried again when there may be water
                try:
                    if "bandages" in failed:
                        raise Stop("no more bandages to make")
                    self.crafts.make("makeshift bandage")
                except Died:
                    raise
                except Stop:
                    if bleeds and "cloth" not in failed:  # it does not stop by itself: what the house has is fetched
                        failed.add("cloth")
                        if self.cotton():
                            failed.discard("bandages")
                            continue
                    if bleeds and "bandages" not in failed and any("pressure" in e.lower() for e in can):
                        failed.add("bandages")  # then with the hands
                        continue
                    failed |= {"bandages", part}
                    if bleeds:
                        self.game.say(f"BLEEDING ({part}) and nothing to stop it with")
        finally:
            self.treating = False
            self.untie()

    def tied_off(self):
        """The limbs with a tourniquet around them."""
        return set(re.findall(r"tourniquet \(([^)]+)\)", str(self.game.ask("gear"))))

    def tie_off(self, part):
        """A tourniquet is on within seconds and lets no blood through: a bandage takes ten minutes to an hour."""
        if part in self.tied_off():
            return
        if not re.search(r"\btourniquet", str(self.game.ask("inv"))):
            return
        self.notes.trips["tied"] = True  # also after a break: it hurts for as long as it is worn
        self.game.ask("wear tourniquet")
        self.game.close()
        self.game.say(f"tourniquet on: {', '.join(sorted(self.tied_off())) or 'no, it did not go on'}")

    def untie(self):
        """Off again where nothing bleeds any more."""
        if not self.notes.trips.get("tied"):
            return
        on = self.tied_off()
        if on & {w["part"] for w in self.bleeding(self.game.state())}:
            return  # `takeoff` cannot be told which one: all of them, once no limb needs it
        for _ in on:
            self.work.activity("takeoff tourniquet")
        left = self.tied_off()
        if not left:
            self.notes.trips.pop("tied")
        self.game.say(f"tourniquet off{', but not from ' + ', '.join(sorted(left)) if left else ''}")

    def disinfect(self):
        """A bite festers within hours, unless it is cleaned with the real thing."""
        for bite in re.findall(r"Bite \(([\w ]+)\)", str(self.game.state()["effects"])):
            for n in range(24):  # a wipe cleans it three times in ten, antiseptic nearly always
                for what in ("antiseptic", "alcohol wipe"):
                    r = self.game.ask("use " + what)
                    if r.get("category") == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":  # of the try before
                        self.game.ask("act YES")
                        r = self.game.ask("use " + what)
                    if parts := [e for e in r.get("menu", {}).get("entries", []) if bite in e]:
                        break
                    self.game.close()
                if not parts:
                    break
                # "a wound here can be treated, do that instead?": no, the bite first
                self.work.activity("pick " + re.search(r"\d+", parts[0])[0], other="no")
                self.game.close()  # the game shows its list again afterwards
                if f"Bite ({bite})" not in str(self.game.state()["effects"]):
                    self.game.say(f"disinfected the bite ({bite}) with {what}" + f", {n + 1}x" * bool(n))
                    break
            if f"Bite ({bite})" in str(self.game.state()["effects"]):
                self.festers = True
                self.game.say(f"BITTEN ({bite}) and no antiseptic at hand")
                if self.mind.breaker and self.sky.hours(self.game.state()) - self.notes.trips.get("bitten", -99) > 12:
                    self.notes.trips["bitten"] = self.sky.hours(self.game.state())
                    self.mind.handback("bitten", f"a bite in the {bite} and no antiseptic at hand", {"go": "carry on"},
                                  self.foes.describe(self.game.state(), []))
                return

    def rest(self, minutes=60, stamina=4.5, pain=True):
        """Until breath (and pain) are fine again. What comes close meanwhile is fought by the guard; while that is off duty,
        as after a fight, the rest is over then, and whoever called looks around: one was bitten to death catching his breath."""
        shut, end = False, None
        self.treat()
        self.soothe()
        for _ in range(minutes * 20):
            s = self.game.state()
            end = end or self.sky.hours(s) + minutes / 60
            if self.sky.hours(s) >= end:
                return
            if self.guard.off and (self.guard.threats(s) or self.combat.chased(s)):
                return
            tired = self.bars(s["stamina"]) < stamina
            if not tired and not (pain and re.search(self.BAD_PAIN, s["pain"], re.I)):
                return
            if tired or self.foes.hostiles(s):
                # Aug 27: half a minute at a time outside the door, and the cow she had run from was upon her before it was over
                self.game.do(f"act pause {3 if s['outside'] and self.combat.outdone(s) else 30}")
                continue
            self.needs()
            if not shut or self.notes.den_tile() and not self.house.in_den(self.game.state()):  # food and drink stand outside of it
                shut = True
                self.house.to_den()
            self.fire.cool_off()
            if not self.work.wait(30):
                raise Stop("no time passes, whatever he does to rest")

    @skill("sleep")
    def sleep(self):
        """Until rested, behind shut doors; gets up for whatever attacks. By day, for who goes out by day, it is a nap: with no
        alarm set he lay down at ten in the morning, "tired", and the whole day was gone."""
        nap, began = 0, self.sky.hours(self.game.state())
        for _ in range(12):
            s = self.game.state()
            if not re.search("tired|exhaust|sleep", s["tiredness"], re.I):
                self.game.say(f"not tired: {s['tiredness'] or 'wide awake'}, {s['time']}")
                return
            if self.sky.dusk() and self.sky.between(s, self.sky.BEFORE_TRIP, 20) and not re.search("dead|exhaust", s["tiredness"], re.I):
                return  # the trip first
            if nap and self.sky.hours(s) - began >= nap - .5:
                self.notes.trips["napped"] = self.sky.hours(s)
                self.game.say(f"up again after a nap, {s['time']}")
                return
            if not nap and self.sky.when() == "day" and not self.sky.dark(s):
                nap = 8 if re.search("dead|exhaust", s["tiredness"], re.I) or self.worst_hp(s) < 3 else 3
            self.needs()
            self.house.to_den()
            left = self.sky.at(s, 17.5) - self.sky.clock(s)  # a trip at dusk is slept away by whoever went to bed in the forenoon
            alarm = min(9, int(left)) if self.sky.dusk() and 3 <= left <= 13 else 0
            if not alarm and self.worst_hp(s) >= 4 and self.kitchen.food_left() < 12:
                alarm = 8  # with nothing to heal and little to eat he slept twelve hours, and the day for gathering with them
            alarm = nap or alarm
            r, asked, told = self.game.ask("act sleep"), 0, None
            while asked < 40:  # for nothing: a question that comes back at another minute is a new one
                asked += 1
                self.game.messages += r.get("messages", [])
                where = r.get("category", "DEFAULTMODE")
                if where == "DEFAULTMODE":
                    break
                if "trouble sleeping" in str(r.get("menu", "")):
                    r = self.game.ask("pick Continue trying to fall asleep and")
                elif where == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
                    s = self.game.ask("state")
                    if self.sky.hours(s) != told:
                        asked, told = 0, self.sky.hours(s)
                    self.work.heed(self.game.question(r), s)
                    r = self.game.ask("act YES" if self.foes.hostiles(s, 8) else "act NO")
                elif where == "POPUP_WAIT":
                    r = self.game.dismiss()
                elif alarm and "Set alarm to" in str(r.get("menu", "")) and \
                        (woken := self.game.ask(f"pick Set alarm to wake up in {alarm} hours"))["ok"]:
                    r = woken
                else:  # sleep now? set the alarm?
                    r = next((r for r in map(self.game.ask, ("pick Yes", "pick No", "act NO")) if r["ok"]), r)
            else:
                raise Stop("the game asks something, see `state`")
            self.game.say(f"slept until {self.game.state()['time']}")

    def napped(self, s):
        """Whether he has slept some hours this very day: still tired after that, he goes to bed in the evening."""
        return not self.sky.dark(s) and 0 <= self.sky.hours(s) - self.notes.trips.get("napped", -99) < 8

    def no_progress(self, s, clock):
        """Asks when a day went by in want of food, or when he only gets worse."""
        now, food = self.sky.hours(s), self.kitchen.food_left()
        if food > self.better[1] or food >= 20:
            self.better = [now, food]
        ill = re.search(r"(?<!Dis)Infected|Septic", str(s["effects"]))
        if now - self.better[0] < 24 and not (ill and now - self.better[0] > 6):
            return
        self.better = [now, food]
        self.mind.handback("no progress", ("infected" if ill else "a day without more food at home") + f", {food} portions left",
                      {"go": "carry on"}, f"{clock}. {self.foes.describe(s, [])} {s['effects']}")

    def ailments(self, s):
        """Signs of what ruins the health over days: {what: [how bad, in words]}."""
        said = f"{s.get('weight_feeling', '')}; {'; '.join(map(str, s['effects']))}"
        bad = {}
        for what, pattern in self.AILING:
            for m in re.finditer(pattern, said, re.I):
                bad[what] = max(bad.get(what, [0, ""]), [m.lastindex, m[0].strip(" (").lower()])
        now, date = self.sky.hours(s), s["date"]
        if not self.walking.away(s) and not self.foes.hostiles(s, 15):
            self.kitchen.pantry()
            self.game.close()
        if "yesterday" in self.kitchen.diet:
            days = self.notes.trips.setdefault("kcal", {})
            today = datetime.strptime(date.split(", ")[-1][:3] + " " + date.split()[-1] + " 2000", "%b %d %Y").toordinal()
            first = self.notes.trips.setdefault("since", min(map(int, days), default=today))  # before that day there was nobody who could eat
            if today > first:
                days[str(today - 1)] = self.kitchen.diet["yesterday"]
            last = [days[k] for k in sorted(days, key=int) if today - 3 <= int(k) < today]
            if len(last) > 1 and sum(last[-2:]) < 2400:
                bad["food"] = [1 + (sum(last[-2:]) < 1200), f"only {' and '.join(map(str, last[-2:]))} kcal eaten on the last two days"]
            elif last and last[-1] < 1000:
                bad["food"] = [1, f"only {last[-1]} kcal eaten yesterday"]
            for k in self.VITAMINS:
                if self.kitchen.diet.get(k, 100) >= 65:
                    self.notes.trips.setdefault("fed", {})[k] = now
                # the menu counts from midnight: before the day's pill it says nothing yet
                elif now - self.notes.trips.setdefault("fed", {}).setdefault(k, now) > 48:
                    bad.setdefault(k, [1 + (self.kitchen.diet[k] < 30), f"{k} intake {self.kitchen.diet[k]}% of the need"])
        wounds = self.notes.trips.setdefault("wounds", {})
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
        now, old = self.sky.hours(s), self.notes.trips.get("ailing", {"at": -99, "seen": {}})
        if not self.mind.breaker or now - self.notes.trips.get("examined", -99) < 2 or self.foes.hostiles(s, 15):
            return
        self.notes.trips["examined"] = now
        bad = self.ailments(s)
        worse = [k for k, v in bad.items() if v[0] > old["seen"].get(k, 0)]
        if not bad or not worse and now - old["at"] < 24:
            self.notes.trips["ailing"] = {**old, "seen": {k: min(v, bad[k][0]) for k, v in old["seen"].items() if k in bad}}
            return
        self.notes.trips["ailing"] = {"at": now, "seen": {k: v[0] for k, v in bad.items()}}
        home, d = not self.walking.away(s), self.kitchen.diet
        stock = ", ".join(f"{name} {kcal} kcal" for name, kcal, *_ in sorted(self.kitchen.larder, key=lambda a: -a[1])[:8]) if home else ""
        raw = ", ".join(f"{n} {re.sub(r'[(].*?[)]', '', what)}" for n, what, *_ in self.kitchen.to_cook()) if home else ""
        options = {"eat": "eat at home until full", "cook": "cook what is raw and boil water, then eat until full",
                   "treat": "see to the wounds", "rest": "stay in for two hours, xN for longer"}
        spots = [(f"fetch_{i + 1}", a) for i, a in enumerate(self.looting.food_spots()[:4])] + \
                [(f"forage_{i + 1}", a) for i, a in enumerate(self.wilds.wild_places()[:3])] + \
                [(f"eggs_{i + 1}", a) for i, a in enumerate(self.hunting.egg_rounds())]
        options |= {k: a[0] for k, a in spots}
        if self.water.water_known():
            options["water"] = self.water.trip_words("fetch water, and boil it")
        options["go"] = "carry on with the day as it is"
        choice, times = self.mind.handback(
            "health", "; ".join(f"{k}: {v[1]}" + (" (new or worse)" if k in worse else "") for k, v in bad.items()), options,
            f"{clock}. {self.foes.describe(s, [])} All parts: " + ", ".join(f"{k} {self.bars(v)}" for k, v in s["hp"].items()) +
            f". {s['hunger']}, {s['thirst']}, {s['tiredness']}. Eaten: {d}. At home {self.kitchen.larder_told()}, "
            f"{self.water.glasses(True)} glasses of clean and {self.water.glasses(False)} of raw water. Ready to eat: {stock or 'nothing'}. "
            f"To cook: {raw or 'nothing'}.", "go")
        if choice == "rest":
            self.house.to_den()
            self.days.pass_time(120 * times)
        elif choice == "water":
            self.machine.hand_over("fetch water, and boil it", self.water.water_trip)
        elif choice == "treat":
            self.house.home()
            self.notes.at_base()
            self.treat()
        elif choice in ("eat", "cook"):
            self.house.home()
            self.notes.at_base()
            if choice == "cook":
                self.kitchen.cook(told=True)
            self.kitchen.eat_up(told=True)
        elif choice in dict(spots):
            self.machine.hand_over(f"for his health, {choice.split('_')[0]}", dict(spots)[choice][1])

    def get_breath(self, s, clock):
        """Home with empty lungs: sit down behind shut doors before anything else. Whoever is winded drops his weapon,
        finds every load too heavy, and is caught while he changes his clothes."""
        if self.walking.away(s) or self.bars(s["stamina"]) >= 3.5:
            return
        self.game.say(f"--- {clock}: out of breath, sitting down first")
        self.house.to_den()
        for _ in range(12):
            s = self.game.state()
            if self.bars(s["stamina"]) >= 4.5:
                break
            self.work.wait(30)
        self.gear.arm()

    @skill("needs")
    def needs(self):
        """Eat, drink and take painkillers as far as needed, from what is at hand."""
        self.meet_needs()  # without the lamp: every switch costs a charge, and in a basement it is dark at each meal
        if self.fire.fire_side and not self.refuge.kept_in(self.game.state()):
            self.notes.at_base()  # counting the water in the store leads down there, and the work waits at the fire

    def meet_needs_inside(self):
        """Working at the fire outside, food and water are still down in the store: in there, and back to the fire.
        Dehydrated beside it, with five litres under the floor, he had "nothing at home against it"."""
        side, self.fire.fire_side = self.fire.fire_side, None
        try:
            self.notes.at_base()
            self.meet_needs()
        finally:
            self.fire.fire_side = side
        self.notes.at_base()

    def why_shut_in(self, s):
        ago = self.sky.hours(s) - self.notes.trips.get("stalked", -99)
        return "Groans or blows were heard near the house in the last ten minutes" if self.foes.heard(s) else \
            f"{self.foes.who_is_about()} was near the house {ago:.1f} hours ago" if 0 <= ago < 8 else "A portal storm is up"

    def steps_home(self, s):
        home = self.notes.base_tile() or s["pos"]
        return max(abs(home[i] - s["pos"][i]) for i in (0, 1))

    BEARS = 1.5  # hours of great thirst behind the shut door, with water at the store, before it is thought over

    def none_there(self, s, why):
        """Whether harmful thirst is all that drives him out, and the store is known to hold nothing against it: then the way to the
        water is the question. Parched he was asked only whether to go five steps for food and drink, into an open house, and
        "eat" was the rule, for a store that had been dry for a day."""
        settled = "parched" not in why.lower() and self.sky.hours(s) < self.notes.trips.get("water_light", -99)
        return bool(re.search("dehydr|parched", why, re.I)) and not re.search("famish|starv", why, re.I) and \
            self.notes.trips.get("stock", 9) < .25 and not settled

    def stays_in(self, s, why):
        """Whether he bears it behind his shut door. Asked each time, the small model sent him out to a soldier for a handful
        of nuts: so there is a question only when hunger or thirst do harm by themselves, or when he is very thirsty in a whole and
        quiet house: waiting with that made him dehydrated, with juicy tins a few steps off."""
        if not re.search("famish|starv|dehydr|parched|very thirsty", why, re.I):
            return True
        if self.refuge.beaten(s):  # no answer opens that door to a hungry man: what beats there comes first, see `Hammered`
            return True
        thirst = not re.search("famish|starv", why, re.I)
        if thirst and not re.search("parched", why, re.I) and self.sky.hours(s) < self.notes.trips.get("water_light", -99):
            return True  # there is none at the store, and that was settled until first light
        if self.none_there(s, why):
            return True
        hole = self.house.breach() or self.notes.trips.get("breach") or next(iter(self.house.gaps), None)
        if re.search("very thirsty", why, re.I) and (hole or self.foes.heard(s)):
            now = self.sky.hours(s)
            if not 0 <= now - self.notes.trips.get("bears_on", -99) < 9:  # not the same thirst as before
                self.notes.trips["bears_since"] = now
            self.notes.trips["bears_on"] = now
            if now - self.notes.trips["bears_since"] < self.BEARS or self.notes.trips.get("stock", 0) < .25:
                return True
            self.notes.trips["bears_since"] = now
        stays = self.mind.judge(
            "hungry", f"{self.house.about(s)} {self.why_shut_in(s)}. He sits behind the shut door of the den and has nothing against it in there; the store is {self.steps_home(s)} steps away, "
            + ("and the house has a hole through which they can walk in." if hole else
               "inside the same locked house: on the way there nothing from outside gets at him."),
            f"The survivor is: {why}. Go there now?",
            {"eat": "go for food and drink, bring some back for the next hours, and shut the door again", "wait": "stay behind the door, and go later"}, "eat") == "wait"
        if not stays:
            self.refuge.errand = self.sky.hours(s)
        return stays

    def meet_needs(self):
        failed, full = set(), set()
        self.visited = set()
        boiled = drew = False
        s = self.game.state()
        if (self.foes.stalked(s) or self.refuge.open_house(s)) and not self.house.in_den(s) and not self.walking.away(s):
            # food and bandages can wait for a shut door
            self.house.to_den()
        self.treat()
        self.people.nurse()
        s = self.game.state()
        if not self.foes.hostiles(s, 15):
            self.guns.fill()
        now = self.sky.hours(s)
        if not self.house.in_den(s) or not self.foes.stalked(s) and \
                re.search("thirst|dehydr|parched|hungry|famish|starv" + ("|peckish" if self.thin(s) else ""),
                          s["thirst"] + s["hunger"], re.I):
            self.notes.at_base()
        home, pos = self.notes.base_tile(), self.game.state()["pos"]
        near = home and home[2] == pos[2] and max(abs(home[0] - pos[0]), abs(home[1] - pos[1])) <= 1
        if not 0 <= now - self.notes.trips.get("vitamins", -99) < 20 and not self.foes.hostiles(s, 15):
            # Out of tins alone comes scurvy. The pills are in his pack, so the den, two steps from the store, will do as well.
            self.notes.trips["vitamins"] = now if near else now - 18  # with none at hand he looks again in two hours
            for pill, holds in (("multivitamin", self.VITAMINS), ("calcium tablet", ["calcium"]), ("vitamin C", ["vitamin c"])):
                for n in range(3):  # one is a quarter to a half of the day's need: by one a day all three stayed short for a week
                    self.kitchen.pantry()
                    self.game.close()
                    if all(self.kitchen.diet.get(k, 100 if n else 0) >= 65 for k in holds) or not self.game.ask(f"eat {pill}").get("ok"):
                        break
                    self.notes.trips["vitamins"] = now
                self.game.close()
            self.kitchen.pantry()
            self.game.close()
            for k in self.VITAMINS:
                if self.kitchen.diet.get(k, 0) >= 65:
                    self.notes.trips.setdefault("fed", {})[k] = now
            for _ in range(4 if near else 0):  # bitter, but what rations lack: a tenth of the day's lime and iron, a quarter of the vitamin C
                if not self.game.ask("eat dandelion").get("ok"):
                    self.game.close()
                    break
        if near and not 0 <= now - self.notes.trips.get("bandaged", -99) < 12 and \
                not self.foes.hostiles(s, 15) and not self.refuge.kept_in(s):
            self.notes.trips["bandaged"] = now  # made in peace: with a wound that bleeds it is too late to look for cloth
            self.bandages(6)
            if not re.search(r"\btourniquet", str(self.game.ask("inv"))):
                try:
                    self.crafts.make("tourniquet")
                    self.game.ask(f"take @{pos[0]},{pos[1]} tourniquet")
                    self.game.close()
                except Died:
                    raise
                except Stop as why:
                    self.game.say(f"no tourniquet: {why}")
        lean = near and not 0 <= now - self.notes.trips.get("dined", -99) < 4 and self.lean(s)
        if lean:
            self.notes.trips["dined"] = now
        if s["thirst"] and self.notes.trips.get("at_fire") and not self.fire.fire_side and not self.walking.away(s) and \
                not self.refuge.kept_in(s) and self.water.water_left() < .2:
            try:
                self.kitchen.from_fire()  # the water stands where he meant to boil it
                self.notes.trips.pop("dry_house", None)
            except Died:
                raise
            except Stop as why:
                self.game.say(f"what stands at the fire place stays there: {why}")
        HUNGRY = "hungry|famish|starv" + ("|peckish" if self.thin(s) else "")
        went_in = False
        drank, came_hungry = False, re.search(HUNGRY, s["hunger"], re.I)  # one glass of water, and the game no longer calls him hungry
        for _ in range(20 if lean else 12):
            s = self.game.state()
            if self.foes.hostiles(s, 15) and self.combat.fight() != "alone":
                continue
            wants = []
            if re.search("thirst|dehydr|parched", s["thirst"], re.I):
                wants.append((s["thirst"], DRINK))
            if re.search(HUNGRY, s["hunger"], re.I) or came_hungry and wants and not re.search("full|engorged", s["hunger"], re.I):
                wants.append((s["hunger"] or "came hungry", FOOD))
            elif lean and self.lean(s):
                wants.append((s["hunger"] or "ate little these days", FOOD))
            if re.search(self.BAD_PAIN, s["pain"], re.I) and self.sky.dose_due(s):
                wants.append((s["pain"], self.PILLS))
            wants = [w for w in wants if w[0] not in failed]
            if not wants:
                break
            # a pill takes a moment, water an hour over tablets: he bore unmanageable pain through it next to 18 aspirins
            wants.sort(key=lambda w: w[1] is not self.PILLS)
            if drank and len(wants) > 1 and wants[1][1] is FOOD:  # by turns: water alone fills the stomach
                wants.insert(0, wants.pop(1))
            why, options = wants[0]
            drank = options is DRINK
            # looked through for water only: once parched, canned fruit counts as a drink too, and the den holds its own
            looked = f"{why}{' in the den' if self.house.in_den(s) else ''}"
            if options is DRINK and 0 <= now - self.notes.trips.get("dry_house", -99) < 6 and self.water.water_left() < .2 and \
                    self.notes.trips.get("dry_when", looked) == looked:
                failed.add(why)  # the kitchen was looked through and holds nothing to drink: no need to walk or ask
                continue
            if options is not self.PILLS:
                shut = self.house.in_den(s) and self.foes.stalked(s)
                if options is DRINK and self.refuge.kept_in(s) and not self.water.drinkable():
                    boils = self.refuge.boils(s, by_day=True) is not None  # in a den behind shut doors it may be all there is for days
                    if not re.search("dehydr|parched" if boils else "very|dehydr|parched", why, re.I) and (boils or not self.house.in_den(s)):
                        self.game.say(f"{why}, and only raw water in reach: waits with that")  # a sick gut costs more water than it holds
                        failed.add(why)
                        full.add(why)
                        continue
                if options is DRINK and not drew and self.house.shut_in(s):
                    drew = True  # once a call: without a bottle or a tablet it is drunk as it stands there
                    if self.water.from_den(s):
                        continue
                if self.house.in_den(s) and (had := self.kitchen.consume(options is DRINK)):  # kept in here for a siege
                    self.game.say("had " + had)
                    continue
                if options is DRINK and self.house.in_den(s):
                    self.water.drunk()  # nothing to drink in here: then none is counted on either
                if shut and self.stays_in(s, why):
                    self.game.say(f"{why}, but {self.why_shut_in(s)}: stays behind the door for now")
                    failed.add(why)
                    if not self.none_there(s, why):
                        full.add(why)
                    continue
                if options is DRINK and near and not boiled and not self.refuge.kept_in(s) and not self.water.boiling and not self.foes.hostiles(s, 15) and \
                        not self.water.drinkable() and self.water.glasses(False) >= 2:
                    boiled = True  # once a call: without wood or a pot it is drunk as it is
                    try:
                        self.kitchen.cook()
                    except Died:
                        raise
                    except Stop as e:
                        self.game.say(f"not boiled: {e}")
                    continue
                had = self.kitchen.consume(options is DRINK)
                if had:
                    if options is DRINK:
                        self.notes.trips.pop("dry_house", None)
                    self.game.say("had " + had)
                    continue
                if not self.kitchen.too_full and not went_in and self.fire.fire_side and not self.refuge.kept_in(s):
                    went_in = True  # once a call
                    self.meet_needs_inside()
                    continue
                if self.kitchen.too_full:
                    self.game.say(f"{why}, but the stomach is full: later")
                    self.kitchen.full_until = now + .5
                    full.add(why)
                if self.kitchen.too_full or not self.notes.at_base():
                    failed.add(why)
                    if options is DRINK and not self.kitchen.too_full:
                        self.notes.trips["dry_house"] = now
                        self.notes.trips["dry_when"] = looked
                continue
            for what in options:
                first = len(self.game.messages)
                if self.work.activity(f"eat {what}", other="no") and \
                        re.search("You (eat|drink|consume|swallow|take|slurp|chew)", " ".join(self.game.messages[first:])):
                    self.game.say("had " + what)
                    self.sky.dose_file.write_text(str(self.sky.hours(s)))
                    break
                if self.kitchen.too_full:  # forcing it down ends in vomiting: later, when the stomach has emptied
                    self.game.say(f"{why}, but the stomach is full: later")
                    self.kitchen.full_until = now + .5
                    failed.add(why)
                    full.add(why)
                    break
            else:
                if not self.notes.at_store(options):
                    failed.add(why)
        news = failed - full - self.lacking
        self.lacking |= failed - full
        if news:
            self.game.say("nothing at hand against: " + ", ".join(news))
        dying = [w for w in failed - full if re.search("dehydr|parched|starv", w, re.I)]
        if dying and not self.walking.away(s) and not self.water.boiling and now - self.begged > 3 and \
                not self.refuge.kept_in(s):  # badly hurt, `Recovering` asks, which knows about waiting for the dark
            # he would wait at home until it kills him
            self.begged = now
            dry = self.water.water_known() and not re.search("starv", " ".join(dying), re.I)
            if self.mind.handback("dying", f"{', '.join(dying)}, and nothing at home against it",
                             ({"water": self.water.trip_words("fetch water now")} if dry else {}) | {"go": "carry on"},
                             self.foes.describe(self.game.state(), []))[0] == "water":
                self.water.provide(True)

    def thin(self, s):
        """Whether he should eat before he is hungry: too light, and there is enough for it."""
        return bool(re.search("underweight|emaciat|skelet|thin", s.get("weight_feeling", ""), re.I)) and \
            not self.walking.away(s) and self.kitchen.food_left() >= 1

    def lean(self, s):
        """Whether he eats though the stomach does not ask for it: berries fill it and feed little, and who waited for
        hunger had 200 kcal a day next to a full larder."""
        return self.ate_little(s) and re.fullmatch("|peckish", s["hunger"], re.I) is not None and \
            not self.walking.away(s) and self.kitchen.food_left() >= 3

    def ate_little(self, s):
        """Whether the last two days' food was less than a body spends, or today's falls behind: after one day of plenty
        92 kcal until midnight went unnoticed."""
        days = self.notes.trips.get("kcal", {})
        last = [days[k] for k in sorted(days, key=int)[-2:]]
        if last and sum(last) / len(last) < 2200:
            return True
        diet = self.kitchen.diet if self.kitchen.diet.get("date") == s["date"] else {}
        return bool(diet) and (diet["yesterday"] < 1800 or diet["today"] < min(2200, 200 * (self.sky.clock(s) - 9)))

    def soothe(self):
        """A pill from the pocket when out: pain slows, and the slow are caught."""
        s = self.game.state()
        if self.walking.away(s) and re.search(self.BAD_PAIN, s["pain"], re.I) and self.sky.dose_due(s) and not self.foes.hostiles(s, 8):
            for pill in self.PILLS:
                if pill in str(self.game.ask("inv").get("inventory")) and self.work.activity(f"eat {pill}", other="no"):
                    self.game.say("had " + pill)
                    self.sky.dose_file.write_text(str(self.sky.hours(s)))
                    return

    def cotton(self):
        """Fetch the sheets of cotton that were seen near here; answers whether there were any."""
        x, y, z = self.game.state()["pos"]
        near = []
        for at, names in self.notes.seen.items():
            ax, ay, az = map(int, at.split(","))
            far = max(abs(ax - x), abs(ay - y))
            if az == z and far <= 20 and any(re.search(r"\bcotton sheet", n) for n in names):
                near.append((far, ax, ay, at))
        for _far, ax, ay, at in sorted(near)[:3]:
            if self.game.do(f"goto @{ax},{ay} 1").get("ok") and self.game.ask(f"take @{ax},{ay} cotton sheet").get("ok"):
                self.game.say(f"fetched cotton sheets @{ax},{ay}")
                return True
            if self.refuge.refused:  # it lies there still
                continue
            self.notes.seen[at] = [n for n in self.notes.seen[at] if "cotton sheet" not in n]
        return False

    def cloth(self):
        """Fetch a bedsheet from somewhere in the house and take it apart."""
        if self.cotton():
            return
        hx, hy, hz = self.notes.base_tile() or self.game.state()["pos"]
        bed = lambda n: re.search(r"(^|[\s>])(bed ?)?sheets?( \(|$)", n) and not re.search("cotton|steel|plastic|metal", n)
        look = self.game.ask("look 25 sheet")
        cx, cy, _z = look["center"]
        beds = {(cx + i["dx"], cy + i["dy"], hz) for i in look["items"] if any(map(bed, i["names"]))}
        for at, names in self.notes.seen.items():  # those remembered from the other rooms count as well
            x, y, z = map(int, at.split(","))
            if abs(z - hz) <= 1 and any(map(bed, names)):  # upstairs is the house too
                beds.add((x, y, z))
        for dist, x, y, z in sorted((max(abs(x - hx), abs(y - hy), 2 * abs(z - hz)), x, y, z) for x, y, z in beds)[:4]:
            if dist <= 1:
                break
            if dist <= 25 and self.walking.to_floor((x, y, z)) and self.game.do(f"goto @{x},{y} 1").get("ok") and self.game.ask(f"take @{x},{y} sheet").get("ok"):
                self.notes.at_base()
                break
            if self.refuge.refused:
                continue
            at = f"{x},{y},{z}"
            self.notes.seen[at] = [n for n in self.notes.seen.get(at, []) if not bed(n)]
        else:
            self.notes.at_base()
            raise Stop("no bedsheet in the house")
        self.crafts.apart("sheet")

    def carried_bandages(self):
        return sum(int(n or 1) for n in re.findall(
            r"(?:(\d+) x )?(?:makeshift |adhesive |bleached |boiled )*bandage", str(self.game.ask("inv").get("inventory", ""))))

    @skill("bandages")
    def bandages(self, enough=9):
        """Some to take along: a wound that bleeds does not wait until home."""
        now = self.sky.hours(self.game.state())
        if 0 <= now - self.no_bandages < 6:
            return
        for _ in range(10):
            have = self.carried_bandages()
            if have >= enough:
                return
            look = self.game.ask("look 6 bandage")
            lying = [i for i in look["items"] if any("progress" not in n for n in i["names"])]
            if lying:
                cx, cy, _z = look["center"]
                self.game.do(f"take @{cx + lying[0]['dx']},{cy + lying[0]['dy']} bandage")
                continue
            try:
                if not self.game.ask("look 1 cotton sheet")["items"] and "bedsheet" not in self.lacking:
                    try:
                        self.cloth()
                    except Died:
                        raise
                    except Stop as why:
                        self.game.say(f"no cloth: {why}")
                        self.lacking.add("bedsheet")
                try:
                    self.crafts.make("makeshift bandage")
                except Died:
                    raise
                except Stop:  # out of cotton patches, duct tape and antiseptic
                    self.crafts.make("3 bandage")
            except Died:
                raise
            except Stop as why:
                self.game.say(f"only {have} bandages: {why}")
                self.no_bandages = now  # the cloth does not come back by asking every half hour
                return

    @skill("rest [MINUTES]")
    def rest_skill(self, minutes=None):
        """Wait in short bits until stamina, pain and health are fine."""
        self.rest(minutes or 60)

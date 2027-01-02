"""Trips out of the house: what there is to do out there, which of it is worth it, and how it went."""
import json
import re
from contextlib import contextmanager
from typing import Callable, NamedTuple

from .part import Interrupted, Part, Stop
from .skills import skill


class Task(NamedTuple):
    """Something to do out there, as the model is told it."""
    text: str
    do: Callable
    risk: float = 9  # of a house, by the map: the rule goes by it when there is no model to ask


class Offer(NamedTuple):
    """Where tasks come from: @p of gives (text, what does it) for each, the best first. A new kind of trip is one more of these."""
    name: str
    of: Callable
    most: int = 4
    by_night: bool = False


OFFERS = (
    Offer("move", lambda me: me.lodging.moves(), 1),
    Offer("old_home", lambda me: me.lodging.left_homes(), 2),
    Offer("left", lambda me: me.loose.trips(), 3, by_night=True),
    Offer("friend", lambda me: me.people.left_behind(), 1),
    Offer("treasure", lambda me: me.looting.treasure_trips(), 3, by_night=True),
    Offer("fetch", lambda me: me.looting.food_spots(), 4, by_night=True),
    Offer("bottles", lambda me: me.water.vessel_trips(), 2),
    Offer("painkillers", lambda me: me.looting.pill_trips(), 1),
    Offer("forage", lambda me: me.wilds.wild_places()),
    Offer("eggs", lambda me: me.hunting.egg_rounds()),
    Offer("wood", lambda me: me.fire.wood_rounds()),
    Offer("water", lambda me: [(me.water.WATER_TRIP, me.water.water_trip)]
          if me.water.water_left() < 5 and me.water.water_known() and not me.water.kept_from(me.game.state()) else [], by_night=True),
)


class Errands(Part):
    """Trips out of the house."""

    def start(self):
        self.chosen = False  # this way was judged worth its danger, with all that is known of it

    def unwound(self):
        self.chosen = False

    def over(self):
        """He is home, or driven back: what was allowed for the sake of the trip is so no longer."""
        self.chosen = False

    @contextmanager
    def meant(self):
        """A trip picked with all that is known of its way: the old marks of danger beside it no longer forbid it."""
        before, self.chosen = self.chosen, True
        try:
            yield
        finally:
            self.chosen = before

    def thought_over(self, hours):
        """An errand by day was weighed and dropped a short while ago: the same is not asked again."""
        return hours - self.notes.trips.get("errand", -99) < 3

    def tasks(self, s):
        """All there is to do but houses."""
        dark = self.sky.dark(s, -1)
        found = [(offer, i, task) for offer in OFFERS if offer.by_night or not dark for i, task in enumerate(offer.of(self)[:offer.most])]
        return {f"{offer.name}_{i + 1}" if offer.most > 1 else offer.name: Task(*task) for offer, i, task in found}

    def houses(self, most, near=False):
        """The houses worth a look, by how far they are from home. @p near: only next door, or far out where few others stand."""
        hx, hy = (p // 24 for p in self.notes.base_tile()[:2])
        out = {}
        for _v, name, x, y, dist, risk in self.places.options():
            if len(out) >= most:
                break
            if self.places.avoided(x, y) or near and dist > 4 and risk >= 2 or not (facts := self.places.way_facts(x, y)):
                continue
            town = sum(max(abs(x - bx), abs(y - by)) <= 3 for bx, by in self.places.built) - 1
            out[f"{x - hx:+d},{y - hy:+d}"] = Task(f"search the {name}, never visited, {town} other buildings close round it, {facts}",
                                                  lambda x=x, y=y, name=name: self.visit(x, y, name), risk)
        return out

    def choose(self, kind, about, question, tasks, stay, rule="stay", up=True):
        """@return the task picked, or None to stay in. Whoever watches may name any other map tile, by its distance from home."""
        options = {k: t.text for k, t in tasks.items()} | {"stay": stay}
        choice = self.mind.judge(kind, about, question, options, rule, up=up)
        if choice not in tasks and (at := re.fullmatch(r"([+-]?\d+),([+-]?\d+)", choice)):
            x, y = (p // 24 + int(d) for p, d in zip(self.notes.base_tile()[:2], at.groups()))
            return Task("to the place picked by hand at " + choice, lambda: self.picked_by_hand(x, y))
        return tasks.get(choice)

    def do(self, task):
        self.game.say(f"--- {self.sky.clock_text(self.game.state())}: {task.text[:150]}")
        self.notes.keep_save()
        self.people.company(task.text[:150])
        try:
            task.do()
        finally:
            self.notes.trips["back"] = self.sky.hours(self.game.ask("state"))

    def errand(self, s):
        """By day: fetch what was seen, or what grows wild, or rather stay in. @return whether he went."""
        self.looting.clear_larders()
        tasks = self.tasks(s) | self.houses(4, near=True)
        if set(tasks) <= {"water"}:
            self.notes.trips["errand"] = self.sky.hours(s)
            return False
        # with two portions left the model stayed in, sure of itself, and nobody was asked: then it is the quiet wood, or whoever watches
        bare = self.kitchen.food_left() < 6
        quiet = [k for k, t in tasks.items() if bare and k.startswith(("fetch", "forage")) and "nothing dangerous is known" in t.text]
        about = self.house.about(s)
        if self.house.put_off or self.water.kept_from(s):  # the wood is quiet, the way out of the door is not
            quiet = []
        elif not quiet and "friend" in tasks and self.body.worst_hp(s) >= 4:  # a companion does not find the way home alone
            quiet = ["friend"]
        task = self.choose("day", about + " More food in store is wanted, and good health.",
                           "What should the survivor do with this part of the day?", tasks, "rest and heal in the house" +
                           ("" if self.sky.when() == "day" else " until dark, when houses and shops can be looted unseen"),
                           (quiet or ["stay"])[0], up="either way" if bare else True)
        if not task:
            self.notes.trips["errand"] = self.sky.hours(s)
            return False
        self.do(task)
        if not self.walking.away(self.game.state()):  # what was brought goes into the pot and the stomach, not on the heap
            self.kitchen.serve()
            if re.search("hungry|famish|starv", self.game.state()["hunger"], re.I):
                self.kitchen.eat_up()
        return True

    def wishes(self):
        """What a trip should bring home."""
        short = ", ".join(f"{k} {self.kitchen.diet[k]}%" for k in ("iron", "calcium", "vitamin c") if self.kitchen.diet.get(k, 100) < 60)
        wanted = self.notes.trips.get("wanted")
        return " Wanted: food, bandages, antiseptic, skill books, a saw, ammunition" + \
            (", bottles and jugs for water. " if self.water.stock is not None and self.water.stock < 3 else ". ") + \
            (f"The food at home lacks vitamins (of the need: {short}); what grows wild has them. " if short else "") + \
            ("There is no working lamp: in a dark house nothing is found. " if self.gear.no_lamp else "") + \
            (f"Could be made at home if the missing were found: {'; '.join(wanted[:3])}. " if wanted else "") + \
            "The more buildings close together, the more zombies."

    def go_out(self, s):
        """Pick the best thing to do outside, do it and bring everything home."""
        self.house.home()
        self.places.pack()
        self.notes.note_items(self.game.do("look 12"))  # what the store holds now
        s = self.game.state()
        houses = self.houses(7)
        tasks = self.tasks(s) | houses
        if not tasks:
            raise Stop("nothing left on the map that is worth a trip")
        lure = self.sky.when() != "day" and self.notes.post_file.exists() and self.body.carried_bandages()
        task = self.choose("trip", self.house.about(s) + self.wishes(),
                           "Where should the survivor go this time, to bring something home and come back alive?", tasks,
                           "stay in for now and rest" + (", and lure enemies to the door one by one by day" if lure else ""),
                           next((k for k, t in houses.items() if t.risk <= 2.6), "stay"))
        if not task:
            raise Stop("nothing now that is worth a trip")
        self.do(task)

    @skill("trip [TIMES]")
    def trip(self, times=1):
        """Get ready for a trip, pick the best thing to do outside, do it and bring everything home, so many times over."""
        for _ in range(times):
            self.days.get_ready()
            self.go_out(self.game.state())

    def picked_by_hand(self, x, y):
        """A map tile named by whoever watches: where he drew water before he draws water, anything else is searched."""
        if any((a // 24, b // 24) == (x, y) for a, b, *_z in self.notes.trips.get("water", [])):
            self.water.water_trip()
        else:
            self.visit(x, y, "place picked by hand")

    def visit(self, x, y, name):
        """Loot that map tile, and remember how it went."""
        before = len(self.game.log_lines)
        hx, hy = (p // 24 for p in self.game.state()["pos"][:2])
        broken = True
        try:
            with self.meant():
                self.looting.loot(f"{x - hx} {y - hy}")
            broken = False
        except Interrupted:
            self.game.say("cut short by a danger")
            raise
        finally:
            self.remember(x, y, name, self.game.log_lines[before:], broken)

    def remember(self, x, y, name, lines, broken):
        """Done with that map tile, or once more, or not before some days have changed what stands in the way."""
        trips, at = self.notes.trips, f"{x},{y}"
        hours = self.sky.hours(self.game.ask("state"))
        nothing = "took: nothing" in lines
        if nothing and self.gear.no_lamp and self.sky.dark(self.game.ask("state")):
            self.game.say("nothing was seen there without a light: it stays on the list")
        elif not broken and not nothing and not any("cut short" in line for line in lines):
            trips["visited"][at] = name
        else:
            tries = trips.setdefault("tries", {})
            tries[at] = tries.get(at, 0) + 1
            if tries[at] >= 2:
                trips.setdefault("later", {})[at] = [name, hours + 24 * 5]
        self.notes.trips_file.write_text(json.dumps(trips))

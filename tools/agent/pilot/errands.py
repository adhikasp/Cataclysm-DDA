"""Trips out of the house."""
import json
import re

from .part import Part, Stop
from .skills import skill


class Errands(Part):
    """Trips out of the house."""

    def start(self):
        self.chosen = False  # this way was judged worth its danger, with all that is known of it

    def errand(self, s, clock):
        """By day: fetch food that was seen, or what grows wild, or rather stay in. @return whether he went."""
        now = self.sky.hours(s)
        if now - self.notes.trips.get("errand", -99) < 3:  # thought over already
            return False
        self.looting.clear_larders()
        todo = {f"treasure_{i + 1}": a for i, a in enumerate(self.looting.treasure_trips()[:3])}
        todo |= {f"fetch_{i + 1}": a for i, a in enumerate(self.looting.food_spots()[:4])}
        todo |= {f"forage_{i + 1}": a for i, a in enumerate(self.wilds.wild_places()[:4])}
        todo |= {f"eggs_{i + 1}": a for i, a in enumerate(self.hunting.egg_rounds())}
        todo |= {f"wood_{i + 1}": a for i, a in enumerate(self.fire.wood_rounds())}
        for _v, name, x, y, dist, risk in self.places.options():  # next door, or far out where few houses stand: worth a look by day too
            if (dist <= 4 or risk < 2) and not self.places.avoided(x, y) and sum(k.startswith("loot") for k in todo) < 4 and \
                    (facts := self.places.way_facts(x, y)):
                town = sum(max(abs(x - bx), abs(y - by)) <= 3 for bx, by in self.places.built) - 1
                todo[f"loot_{len(todo) + 1}"] = (f"search the {name}, never visited, {town} other buildings close round it, {facts}",
                                                lambda x=x, y=y, name=name: (self.notes.keep_save(), self.visit(x, y, name)))
        if not todo:
            return False
        if self.water.water_left() < 5 and self.water.water_known():
            todo["water"] = self.water.WATER_TRIP, self.water.water_trip
        options = {k: a[0] for k, a in todo.items()}
        options["stay"] = "rest and heal in the house" + \
            ("" if self.notes.trips.get("hours") == "day" else " until dark, when houses and shops can be looted unseen")
        choice = self.mind.judge("day", self.house.about(s) + " More food in store is wanted, and good health.",
                            "What should the survivor do with this part of the day?", options, "stay", up=True)
        if at := re.fullmatch(r"([+-]?\d+),([+-]?\d+)", choice):  # a place picked by whoever watches
            x, y = (p // 24 + int(d) for p, d in zip(self.notes.base_tile()[:2], at.groups()))
            options[choice] = "to the place picked by hand at " + choice
            todo[choice] = (options[choice], lambda: (self.notes.keep_save(), self.picked_by_hand(x, y)))
        if choice not in todo:
            self.notes.trips["errand"] = now
            return False
        self.game.say(f"--- {clock}: {options[choice][:150]}")
        todo[choice][1]()
        if not self.walking.away(self.game.state()):  # what was brought goes into the pot and the stomach, not on the heap
            self.kitchen.serve()
            if re.search("hungry|famish|starv", self.game.state()["hunger"], re.I):
                self.kitchen.eat_up()
        return True

    @skill("trip [TIMES]")
    def trip(self, times=1):
        """Pick the best thing to do outside, do it and bring everything home, so many times over."""
        for _ in range(times):
            self.house.home()
            self.combat.pulp(8)
            self.places.fit_for_trip()
            self.notes.note_items(self.game.do("look 12"))  # what the store holds now
            found = self.places.options()
            found = [o for o in found if not self.places.avoided(o[2], o[3])]
            s = self.game.state()
            if not self.sky.dark(s, -1) and not self.sky.out_hours(s) and self.sky.hours(s) - self.notes.trips.get("errand", -99) < 3:  # asked and answered: he rests by day
                raise Stop("nothing now that is worth a trip")
            hx, hy = (p // 24 for p in self.notes.base_tile()[:2])
            places, todo = {}, {f"treasure_{i + 1}": a for i, a in enumerate(self.looting.treasure_trips()[:3])}
            todo |= {f"fetch_{i + 1}": a for i, a in enumerate(self.looting.food_spots()[:3])}
            if not self.sky.dark(s, -1):
                todo |= {f"forage_{i + 1}": a for i, a in enumerate(self.wilds.wild_places()[:3])}
                todo |= {f"eggs_{i + 1}": a for i, a in enumerate(self.hunting.egg_rounds())}
                todo |= {f"wood_{i + 1}": a for i, a in enumerate(self.fire.wood_rounds())}
                todo |= {f"forage_{i + 1}": a for i, a in enumerate(self.wilds.wild_places()[:2])}
            if self.water.water_left() < 5 and self.water.water_known():
                todo["water"] = self.water.WATER_TRIP, self.water.water_trip
            short = ", ".join(f"{k} {self.kitchen.diet[k]}%" for k in ("iron", "calcium", "vitamin c") if self.kitchen.diet.get(k, 100) < 60)
            for o in found[:12]:
                if len(places) < 7 and (facts := self.places.way_facts(o[2], o[3])):
                    near = sum(max(abs(o[2] - bx), abs(o[3] - by)) <= 3 for bx, by in self.places.built) - 1
                    places[f"{o[2] - hx:+d},{o[3] - hy:+d}"] = (o, f"loot the {o[1]}, {facts}; {near} other buildings near it")
            options = {k: a[0] for k, a in todo.items()} | {k: a[1] for k, a in places.items()}
            if not options:
                raise Stop("nothing left on the map that is worth a trip")
            options["stay"] = "stay in for now and rest" + \
                (", and lure enemies to the door one by one by day" if self.notes.trips.get("hours") != "day" and self.notes.post_file.exists()
                 and self.body.carried_bandages() else "")
            first = next((k for k, (o, _f) in places.items() if o[5] <= 2.6), "stay")
            choice = self.mind.judge("trip", self.house.about(s) + " Wanted: food, bandages, antiseptic, skill books, a saw, ammunition"
                                + (", bottles and jugs for water. " if self.water.stock is not None and self.water.stock < 3 else ". ")
                                + (f"The food at home lacks vitamins (of the need: {short}); what grows wild has them. " if short else "")
                                + ("There is no working lamp: in a dark house nothing is found. " if self.gear.no_lamp else "")
                                + ("Could be made at home if the missing were found: " + "; ".join(self.notes.trips["wanted"][:3]) + ". "
                                   if self.notes.trips.get("wanted") else "") +
                                "The more buildings close together, the more zombies.",
                                "Where should the survivor go this time, to bring something home and come back alive?",
                                options, first, up=True)
            if choice in todo:
                self.game.say(f"--- {self.sky.clock_text(s)}: {options[choice][:150]}")
                self.notes.keep_save()
                self.people.company(options[choice][:150])
                todo[choice][1]()
                self.notes.trips["back"] = self.sky.hours(self.game.state())
                continue
            if choice in places:
                _v, name, x, y, dist, risk = places[choice][0]
            elif at := re.fullmatch(r"([+-]?\d+),([+-]?\d+)", choice):  # any other, picked by whoever watches
                dx, dy = int(at[1]), int(at[2])
                name, x, y, dist, risk = "place picked by hand", hx + dx, hy + dy, max(abs(dx), abs(dy)), 0
            else:
                raise Stop("nothing tonight that is worth a trip")
            self.game.say(f"--- {s['date'].split(', ')[-1]} {s['time']}: to the {name}, {dist} map tiles, risk {risk:.1f}")
            self.notes.keep_save()
            self.people.company(f"go to the {name}, {dist} map tiles away")
            if name == "place picked by hand":
                self.picked_by_hand(x, y)
            else:
                self.visit(x, y, name)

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
        self.chosen = True  # with the dangers on the way told beforehand
        try:
            self.looting.loot(f"{x - hx} {y - hy}")
        finally:
            self.chosen = False
        new = self.game.log_lines[before:]
        if self.gear.no_lamp and self.sky.dark(self.game.state()) and "took: nothing" in new:
            self.game.say("nothing was seen there without a light: it stays on the list")
        elif not any("cut short" in line or line == "took: nothing" for line in new):
            self.notes.trips["visited"][f"{x},{y}"] = name
        else:  # broken off, or nothing seen: once more, then not before some days have changed what stands in the way
            tries = self.notes.trips.setdefault("tries", {})
            tries[f"{x},{y}"] = tries.get(f"{x},{y}", 0) + 1
            if tries[f"{x},{y}"] >= 2:
                self.notes.trips.setdefault("later", {})[f"{x},{y}"] = [name, self.sky.hours(self.game.state()) + 24 * 5]
        self.notes.trips["back"] = self.sky.hours(self.game.state())
        self.notes.trips_file.write_text(json.dumps(self.notes.trips))

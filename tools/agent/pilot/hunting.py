"""Birds, eggs and stones to throw."""
import json
import re
import time

from .part import Died, Part, Stop


class Hunting(Part):
    """Birds, eggs and stones to throw."""

    FOWL = r"^(chicken|domestic (duck|goose|turkey)|(wild )?turkey|goose|pheasant|ruffed grouse|grouse|rabbit|cottontail)"

    def egg_rounds(self):
        """Where hens walked about in the last two days and nobody looked for eggs in the last twelve hours, as
        (facts, what to call): they lay every day, so this food grows back."""
        s = self.game.state()
        now, home, out = self.sky.hours(s), [p // 24 for p in self.notes.base_tile()[:2]], []
        if not self.sky.between(s, 5, 18):  # a round takes two hours, and nobody sees a bird, or what hunts him, in the dark
            return out
        been = self.notes.trips.setdefault("egg_rounds", {})
        hens = [tuple(map(int, at.split(","))) for at, when in self.notes.trips.get("hens", {}).items() if 0 <= now - when < 48]
        far = lambda a, b: max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        left = sorted((h for h in hens if far(h, home) <= 7 and not self.places.avoided(*h) and
                       not any(now - when < 12 and far(h, tuple(map(int, at.split(",")))) <= 1 for at, when in been.items())),
                      key=lambda h: far(h, home))
        while left and len(out) < 2:
            first = left[0]
            group = [h for h in left if far(h, first) <= 2]
            left = [h for h in left if h not in group]
            if facts := self.places.way_facts(*first):
                out.append((f"hunt birds with thrown rocks by day (one feeds for half a day) and gather eggs where {len(group)} patches of ground had hens on them, "
                            f"last {min(now - self.notes.trips['hens'][f'{x},{y}'] for x, y in group):.0f} hours ago, {facts}",
                            lambda group=group: self.gather_eggs(group)))
        return out

    def rocks(self):
        """How many throwing rocks are carried."""
        return sum(int(n or 1) for n in re.findall(r"(?:(\d+) x |[:>,\"] ?)rock\b", json.dumps(self.game.ask("inv"))))

    def bring_rocks(self, most=7):
        """The rocks that lie at home come along: where the birds are, there may lie none. More than @p most stay at home."""
        if (spare := self.rocks() - most) > 0:
            self.game.ask(f"drop {spare} rock")
        for i in self.game.ask("look 9 rock").get("items", []):
            if self.rocks() < most and any(re.fullmatch(r"(\d+ x )?rock", n) for n in i["names"]) and \
                    self.game.ask(f"goto {i['dx']} {i['dy']}")["ok"]:
                self.game.ask("take rock")
                break

    def pick_rocks(self, near):
        """Take the rocks in sight so far off."""
        x, y = self.game.state()["pos"][:2]
        spots = [(x + i["dx"], y + i["dy"]) for i in self.game.ask(f"look {near} rock").get("items", [])
                 if any(re.fullmatch(r"(\d+ x )?rock", n) for n in i["names"])]
        for at in sorted(spots, key=lambda p: max(abs(p[0] - x), abs(p[1] - y))):
            if self.game.ask(f"goto @{at[0]},{at[1]}")["ok"]:
                self.game.ask("take rock")

    def practise(self, seconds=40):
        """Rocks thrown along a room at home train the arm up to skill 2, where they begin to hit birds."""
        end, thrown, drop, searched = time.time() + seconds, 0, None, set()
        weapon = self.guns.plain(self.game.state()["wielding"])
        try:
            while time.time() < end:
                s = self.game.state()
                if self.foes.hostiles(s, 20) or self.body.bars(s["stamina"]) < 3:
                    break
                x, y = s["pos"][:2]
                if self.guns.plain(s["wielding"]) != "rock" and not (self.rocks() and self.gear.wield("rock")):
                    self.pick_rocks(9)
                    if not self.rocks():  # a dark room shows only what lies next to you: look where they flew
                        if not drop or drop in searched or not self.game.ask(f"goto @{drop[0]},{drop[1]}")["ok"]:
                            break
                        searched.add(drop)
                    continue
                searched.clear()
                line = drop
                if not line or line == (x, y):  # the longest free line from here, along a row or a column
                    rx, ry = s["map_radius"]
                    free = self.house.spread(s, [(0, 0)])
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
                if self.game.ask("act throw_wielded").get("category") != "TARGET":
                    self.game.close()
                    break
                for _ in range(abs(line[0] - x)):
                    self.game.ask("act RIGHT" if line[0] > x else "act LEFT")
                for _ in range(abs(line[1] - y)):
                    self.game.ask("act DOWN" if line[1] > y else "act UP")
                r = self.game.ask("act FIRE")
                if r.get("category") == "TARGET" or not r.get("ok"):
                    self.game.close()
                    break
                thrown += 1
            if drop and not self.foes.hostiles(self.game.state(), 20):
                self.game.ask(f"goto @{drop[0]},{drop[1]}")
                self.pick_rocks(9)
        finally:
            if weapon not in ("nothing", "rock") and self.guns.plain(self.game.ask("state").get("wielding", "")) != weapon and \
                    not self.gear.wield(weapon):
                self.gear.recover(weapon)
        self.game.say(f"practised throwing: {thrown} rocks")
        return thrown

    def hunt_birds(self, minutes=40):
        """Throw rocks at the birds in sight: they run from who comes within six tiles, but not from what is thrown
        from seven. One is worth a dozen eggs. The weapon lies at the feet only while rocks fly."""
        began, got, thrown = self.sky.hours(self.game.state()), 0, 0
        weapon = self.game.state()["wielding"]
        armed = weapon not in ("nothing", "") and self.guns.plain(weapon) != "rock"
        bare, why = self.guns.plain(weapon), "long enough"
        try:
            for _ in range(40):
                s = self.game.state()
                if (self.sky.hours(s) - began) * 60 > minutes:
                    break
                if why := "near: " + self.foes.hostiles(s, 25)[0]["name"] if self.foes.hostiles(s, 25) else self.body.unfit(s) or self.body.sore_abroad(s):
                    break
                why = "long enough"
                birds = sorted((c for c in s.get("creatures", []) if re.search(self.FOWL, c["name"]) and not c.get("dz")
                                and c["dist"] <= 45), key=lambda c: c["dist"])
                x, y = s["pos"][:2]
                if self.sky.dark(s) or not birds:
                    why = "too dark" if self.sky.dark(s) else "no birds in sight"
                    break
                if self.rocks() < 4:
                    spots = [(x + i["dx"], y + i["dy"]) for i in self.game.ask("look 25 rock").get("items", [])
                             if any(re.fullmatch(r"(\d+ x )?rock", n) for n in i["names"])]
                    at, had = (x, y), self.rocks()
                    for _ in range(min(7, len(spots))):
                        at = min(spots, key=lambda p: max(abs(p[0] - at[0]), abs(p[1] - at[1])))
                        spots.remove(at)
                        self.game.do(f"goto @{at[0]},{at[1]}")
                        if self.foes.hostiles(self.game.state(), 25):
                            break
                        if self.game.ask("take rock")["ok"] and self.rocks() - had >= 7:
                            break
                    if self.rocks() <= had:
                        why = "no rocks"
                        break
                    continue
                c = birds[0]
                if c["dist"] > 8:
                    self.game.do(f"goto @{x + c['dx']},{y + c['dy']} 7")
                    if self.game.state()["pos"][:2] == [x, y]:
                        why = "no way to the birds"
                        break
                    continue
                for _ in range(10):  # from one spot, as long as there are rocks and the bird stays
                    s = self.game.state()
                    near = [d for d in s["creatures"] if re.search(self.FOWL, d["name"]) and not d.get("dz") and d["dist"] <= 10]
                    if not near or self.foes.hostiles(s, 20) or not self.rocks() and self.guns.plain(s["wielding"]) != "rock" or \
                            not self.gear.wield("rock"):
                        break
                    r = self.game.ask("act throw_wielded")
                    if r.get("category") != "TARGET":
                        self.game.close()
                        break
                    r = self.game.ask("act FIRE")
                    if r.get("category") == "TARGET":  # it ran out of reach: nothing flew, and the aim is still open
                        self.game.close()
                        break
                    thrown += 1
                    if dead := re.search(r"The ([a-z ]+) dies!", " ".join(r.get("messages", []))):
                        got += 1
                        self.game.say(f"killed a {dead[1]} with a rock")
                        break
                if armed:
                    self.gear.wield(bare)
                x, y = self.game.state()["pos"][:2]
                for i in self.game.ask("look 20 corpse of a").get("items", []):
                    for n in i["names"]:
                        if re.search("corpse of a " + self.FOWL[1:], n) and "rotten" not in n:
                            self.game.do(f"goto @{x + i['dx']},{y + i['dy']}")
                            self.game.ask("take corpse of a")
        finally:
            if armed and self.guns.plain(self.game.ask("state").get("wielding", "")) != bare and not self.gear.wield(bare):
                self.gear.recover(bare)
        self.game.say(f"hunted birds: {got} with {thrown} rocks, stopped: {why}")
        return got

    def gather_eggs(self, group):
        """Walk over those map tiles, pick up every egg in sight that is not rotten, and hunt the birds themselves."""
        got = 0
        self.notes.keep_save()
        self.bring_rocks()
        with self.errands.meant():
            try:
                queue, began = list(group[:5]), self.sky.hours(self.game.state())
                for _ in range(8):
                    here = [p // 24 for p in self.game.state()["pos"][:2]]
                    hens, been = (self.notes.trips.setdefault(k, {}) for k in ("hens", "egg_rounds"))  # a question on the way reads them anew
                    far = lambda at: max(abs(at[0] - here[0]), abs(at[1] - here[1]))
                    fresh = [at for k, when in hens.items() if when >= began and been.get(k, 0) < began
                             for at in [tuple(map(int, k.split(",")))] if far(at) <= 2 and not self.places.avoided(*at)]
                    if not fresh + queue:
                        break
                    x, y = min(fresh or queue, key=far)  # birds wander: go where one was seen on this very walk
                    queue = [at for at in queue if at != (x, y)]
                    been[f"{x},{y}"] = self.sky.hours(self.game.state())
                    try:
                        if [x, y] != here:
                            self.walking.go(f"{x - here[0]} {y - here[1]}")
                    except Stop as why:
                        if "no known way" not in str(why):
                            raise
                        continue  # the other patches may be open
                    tried = set()
                    for _ in range(20):
                        look = self.game.ask("look 40 egg")
                        cx, cy = look["center"][:2]
                        eggs = [(max(abs(i["dx"]), abs(i["dy"])), cx + i["dx"], cy + i["dy"], n) for i in look["items"] for n in i["names"]
                                if re.search(r"\begg\b(?! carton)", n) and "rotten" not in n]
                        eggs = [e for e in eggs if e[1:3] not in tried]
                        if not eggs:
                            break
                        _far, ex, ey, name = min(eggs)
                        tried.add((ex, ey))
                        self.walking.go(f"@{ex},{ey}")
                        self.wilds.gather([(ex, ey, [name])])
                        got += 1
                    self.hunt_birds()
                    if self.notes.trips["hens"].get(f"{x},{y}", began) < began:
                        del self.notes.trips["hens"][f"{x},{y}"]  # none there any more
            except Died:
                raise
            except Stop as why:
                self.game.say(f"cut short: {why}")
            finally:
                self.notes.trips_file.write_text(json.dumps(self.notes.trips))
        self.game.say(f"eggs from {got} places")
        self.house.home()
        self.gear.stash()

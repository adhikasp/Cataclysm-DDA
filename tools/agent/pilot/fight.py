"""One fight, turn by turn: look, see which moves there are, pick one, make it.

What to do about the enemies as a whole (fight, leave, pass by) is decided once in `Combat.encounter`; here it is carried out.
The moves stand in `moves.py`, what the rule thinks best in `Fight.rules`, and when neither rule nor model is good enough in `Fight.doubt`.
"""
import json
import re
from types import SimpleNamespace

from .loose import TORN
from .moves import MOVES
from .part import Part, Stop
from .tables import GUN

OVER, AGAIN = "over", "again"  # nobody is near any more; something was done, so look again


class Turn(SimpleNamespace):
    """What a single look around told: who stands where, and what that means for him."""
    options = {}  # what has been found possible so far


class Fight(Part):
    """One fight, made anew for each. Everything that is remembered from one turn to the next stands in here."""

    DEAD = re.compile(r"\bdies\b|kill|destroy")

    def __init__(self, combat, within):
        vars(self).update({name: part for name, part in vars(combat).items() if isinstance(part, Part)})
        self.within = within  # metres: farther off they are none of our business
        self.first = len(self.game.messages)
        self.moves, self.useless = [], set()  # all so far; those that just came to nothing
        self.lamp = False
        self.armed = True  # until the bags were searched for a loaded gun
        self.unarmed = False  # there is no weapon that these hands can hold
        self.weapon = None
        self.gun = None  # the loaded gun that was in hand when it began
        self.bags, self.bags_at = [], None
        self.lurking, self.unseen = False, 0
        self.gas = "tear gas sprayer" in " ".join(self.game.ask("inv tear").get("inventory", []))
        self.stunner = "stun gun" in " ".join(self.game.ask("inv stun gun").get("inventory", [])) and self.guns.charged("stun gun")
        self.homeward = [99, 0]  # the nearest to the house that going there has brought him, and the steps since that brought him no nearer
        self.sprayed = {}  # name: the turn it got the gas
        self.ignored, self.last = 0, 99  # waits and steps toward them in a row in which nothing came closer
        self.closest = 99  # the closest in this stand-off: whoever swings back and forth behind a fence does not come
        self.nearest = None
        self.seen_at = []  # (name, x, y) of them when they were last in sight
        self.burned = 0  # how often he stepped out of acid or fire
        self.waded = 0  # how often he went for dry land from what only swims
        self.met = {}  # name: (the move, x, y, pace) where each kind was last seen, for when it is out of sight
        self.orders = []  # the next moves, as answered by whoever watches
        self.told = None  # (health, worst limb, how many beside him) when whoever watches said to strike: holds until one is worse
        self.asked, self.asked_hp = -9, None  # the move of the last such question, and the health then
        self.asked_limb = self.body.worst_limb(self.game.state())
        self.asked_blow = 2 * self.foes.BRISK  # seconds a blow takes: told when it gets this slow, and again at twice that
        self.asked_odds = 0  # ask about the odds again only when they got worse than this
        self.hidden = 0  # times he has kept still in a dark house in this fight
        self.mine, self.torn = None, 0  # what he carried when they took hold of him, and how often a pocket was torn open since
        self.dents = []  # health of the nearest one, turn by turn: blows that change nothing are given up

    AWAY = "hide", "to_den", "indoors", "go_home", "walk_away", "run_away"  # unseen where he is, or his own door: every other way only goes on

    def came_nearer(self, before):
        """After some steps toward the house: whether they led there, or only on around the crowd."""
        home, at = self.notes.base_tile(), self.game.ask("state")["pos"]
        best, vain = self.homeward
        off = lambda a, b: max(abs(a[0] - b[0]), abs(a[1] - b[1]))
        self.homeward = [off(at, home), 0] if off(at, home) < best else [best, vain + off(at, before)]

    def news(self):
        """The game's messages since it began."""
        return self.game.messages[self.first:]

    def jammed(self, gun):
        """Whether that gun stopped in this fight and has not fired since."""
        last = next((m for m in reversed(self.news()) if self.guns.JAM.search(m) or re.search(r"^You (?:fire|shoot)", m)), "")
        return bool(self.guns.JAM.search(last)) and self.stopped_gun(last, gun)

    def stopped_gun(self, message, gun):
        """The message names the gun without its marks for wear and mods."""
        return re.sub(r"\+\d+.*", "", self.guns.plain(gun)).lower() in message.lower()

    def run(self):
        """@return "alone" if they were left alone, or None."""
        self.combat.fled = None
        for _ in range(400):
            how = self.turn()
            if how == "alone":
                return how
            if how == OVER:
                self.combat.got_away(self)
                if self.moves and self.moves[-1] in ("walk_away", "run_away") and self.combat.get_clear(self):
                    continue
                return self.wrap_up()
        self.mind.handback("fight", "this fight does not end", {"go": "leave this fight and carry on"})
        raise Stop("this fight does not end")

    def turn(self):
        t = self.look()
        if not isinstance(t, Turn):
            return t
        self.weigh(t)
        t.options, t.calls = {}, {}
        for possible in MOVES:
            for key, text, call in possible(self, t):
                if key not in self.useless:
                    t.options[key], t.calls[key] = text, call
        t.stance, fresh = ("leave", False) if t.saved else self.combat.encounter(t.s, t.foes, t.options, t.odds, t.rifle, t.strong) if t.options else (None, False)
        if fresh:  # the answer may have taken a while, and moves by hand
            return AGAIN
        t.every = dict(t.options)
        # what crawls is passed by on the way out: for it, the errand is not broken off at the front door
        t.plods = bool(self.combat.aim) and not re.search(r"\b(home|house)\b", self.combat.aim) and all(self.foes.pace(c) < .5 for c in t.foes)
        self.keep_to(t)
        if not t.options:  # nothing left to try but what failed before
            if not self.mind.breaker:
                raise Stop(f"no move left: {self.foes.describe(t.s, t.foes)}")
            self.mind.handback("fight", "no move left that has not just failed", {"go": "look again, all moves are open"},
                               self.foes.describe(t.s, t.foes))
            self.useless.clear()
            return AGAIN
        t.away = next((k for k in (("carry_on", "walk_away") if t.plods else ()) + self.AWAY if k in t.options), None)
        choice = self.choose(t)
        if not choice:
            return AGAIN
        self.moves.append(choice)
        if choice == "carry_on":
            if self.bags:
                self.loose.fetch(self.bags, self.bags_at, 5)
            return "alone"
        self.make(t, choice)
        return AGAIN

    def look(self):
        """@return this turn, or what to do instead of one."""
        s = self.game.state()
        foes = sorted(self.foes.hostiles(s), key=lambda c: c["dist"])
        # before any blow or wait: it takes his feet at every turn. Whoever holds him has to be dealt with first
        if self.burned < 12 and "Grabbed" not in str(s["effects"]) and self.air.burns(s):
            self.burned += 1
            if self.air.step_out(s, foes):
                return AGAIN
        if not foes and self.lurking and self.unseen < 15:  # darts out of sight between its bites, and comes back
            self.unseen += 1
            self.game.do("act pause")
            return AGAIN
        if not foes or foes[0]["dist"] > self.within:
            return OVER
        if all(re.search(self.foes.SWIMMERS, c["name"]) for c in foes) and self.waded < 12:  # no fight: it cannot leave the water, he can
            self.waded += 1
            if self.house.ashore(s, foes):
                return AGAIN
        c = foes[0]
        self.seen_at = [(c["name"], s["pos"][0] + c["dx"], s["pos"][1] + c["dy"]) for c in foes]
        self.met.update({name: (len(self.moves), x, y, self.foes.pace(c)) for c, (name, x, y) in zip(foes, self.seen_at)})
        if not self.lamp and not self.gear.torch and not self.air.blind(s) and not s["outside"] and c["dist"] <= 6 and self.sky.dark(s, -0.5):
            self.lamp = True
            self.gear.flashlight(True)
            return AGAIN
        self.lurking, self.unseen = c["dist"] <= 4 and self.foes.pace(c) >= 1.25, 0
        self.foes.stalked(s)
        self.last, self.nearest = c["dist"], c["name"]
        if self.moves[-1:] not in (["wait"], ["approach"]) or c["dist"] <= 1:
            self.ignored, self.closest = 0, c["dist"]
        elif c["dist"] < self.closest:
            self.ignored, self.closest = 0, c["dist"]
        else:
            self.ignored += 1
        # far off it has not noticed us; nearer, water or a fence is between us, if it stays put that long
        # unless it is at the wall to get in; with nobody to ask he waits for it a while longer
        breaking = self.house.battered(s, foes) and self.ignored < (400 if self.mind.breaker else 40)
        beset = self.people.beset(s, foes)  # what holds a companion comes no nearer for that reason
        if self.ignored >= (20 if beset else 3 if self.last > 8 else 8) and self.last > 1 and self.body.bars(s["stamina"]) >= 4 and not breaking:
            self.game.say(f"left alone: {c['name']} {self.last} m away does not come")
            self.foes.guarded(s, c)
            if self.bags:
                self.loose.fetch(self.bags, self.bags_at, min(12, self.last - 1))
            return "alone"
        if s["wielding"] != "nothing":
            self.weapon = self.weapon or re.search(GUN, s["wielding"], re.I) and self.gear.for_blows() or s["wielding"]
        elif self.weapon and not self.unarmed and self.moves[-1:] != ["take_weapon"]:
            if self.combat.lost != self.weapon:
                self.game.say(f"the {self.weapon} is out of our hands: " + " ".join(self.game.messages[-3:])[:200])
            self.combat.lost = self.weapon
        # not for one far off: most never come, and the bags must be fetched again
        # and not for one a step or two away: it takes hold while the hands are at the straps
        bagged = re.search(GUN, s["wielding"], re.I) and self.weapon != s["wielding"]  # what he needs next is in there
        # nor before those he will leave anyway: the rifle stayed behind in the pack, and he came back to them for it
        bagged = bagged or self.combat.leaving(s) or self.foes.odds(s, foes) > 1
        # nor on a walk by night or day what holds the rifle: whatever drives him on from there, it stays behind
        bagged = bagged or self.guard.passing and any(self.guns.LONG.search(line) for line in self.game.ask("inv").get("inventory", []) if " > " in line)
        if self.bags_at is None and not bagged and not {"break_free", *self.walking.WALKS} & set(self.moves) and 3 <= c["dist"] <= 7 and \
                (c["dist"] - 1) / max(.1, self.foes.pace(c)) >= 2:
            self.bags_at = s["pos"]
            self.bags = self.gear.lighten()
            if self.bags:
                return AGAIN
        # not on the run: the second it takes is the head start, and the spear lies where the bear comes
        running = self.combat.leaving(s) and not self.combat.cornered
        if c["dist"] <= 5 and not running and s["wielding"] != "nothing" and not re.search(GUN, s["wielding"], re.I):
            self.gear.suit(foes)
        return Turn(s=s, foes=foes, breaking=breaking and self.ignored >= 3, beset=beset, near=[c for c in foes if c["dist"] <= 1])

    def weigh(self, t):
        """What the moves and the rule go by."""
        s, foes = t.s, t.foes
        t.crawls = any("leg" in k and self.body.bars(v) == 0 for k, v in s["hp"].items())  # getting up only fails
        gripped = set(re.findall(r"Grabbed \(([\w ]+)\)", str(s["effects"])))
        t.held = t.crawls or "Grabbed" in str(s["effects"])
        # a held hand drops the weapon and a held head gets no air; any step or pause tries to break loose
        t.choked = not t.crawls and any(re.search("hand|arm|head", g) for g in gripped)
        t.foul = self.air.foul(s, 0)
        t.pressed = self.house.pressed(foes)
        t.sides, t.gap = self.house.narrow(self.house.with_openings(s), foes)
        t.walls = self.house.walls(s)
        t.hidden = self.foes.unseen(s, foes)
        t.breath = self.body.bars(s["stamina"])
        t.near_by = False  # his own weapon lies at his feet
        t.guns = self.guns.at_hand() if self.armed and foes[0]["dist"] <= 15 else []
        self.armed = bool(t.guns) or foes[0]["dist"] > 15
        t.in_hand = bool(t.guns) and self.guns.plain(t.guns[0][1]) in self.guns.plain(s["wielding"])
        t.jammed = t.in_hand and self.jammed(s["wielding"])
        # beside them or in their grip, both arms free, and the blows do nothing: then the seconds for the gun on the back are well spent
        t.vain = bool(t.near) and not t.in_hand and not t.choked and not t.crawls and \
            all(c.get("harm", 9) < 1 and (t.held or self.foes.pace(c) < 1.25) for c in t.near)
        # shot empty it is a slow club that harms nobody: a zombie six metres off, 17 rounds in the pouch, and he stood waiting
        # with the empty rifle; then he struck with it, five seconds a blow, until they had hold of him
        t.empty = foes[0]["dist"] <= 15 and not t.in_hand and bool(self.guns.LONG.search(s["wielding"]) or self.guns.SHORT.search(s["wielding"]))
        t.spent = bool(self.guns.LONG.search(s["wielding"]) or self.guns.SHORT.search(s["wielding"])) and self.guns.spent()
        dead = [m for m in self.news() if self.DEAD.search(m)]
        behind = [{**c, "health": "|||||"} for c in self.lost(t) if not any(c["name"] in m for m in dead)]
        # one that is too strong for him all alone counts on when the fog hides it: a hulking horror dropped out of sight, he
        # stayed to fight the dog that was left, and half a minute later it had him
        t.strong = [c for c in behind + self.noted(t, dead) if c["dist"] <= 40 and self.foes.pace(c) >= 1 and self.foes.odds(s, [c]) > 1]
        t.odds = self.foes.odds(s, foes + t.strong, t.sides <= 1, loaded=t.in_hand and not t.jammed) + t.hidden
        # and with his own weapon in place of the gun, also for those that only just went out of sight; the harm that the game
        # names is that of the gun as a club
        t.bare = self.foes.odds({**s, "wielding": self.weapon or "nothing"}, [{k: v for k, v in c.items() if k != "harm"} for c in foes] + behind,
                                t.sides <= 1, loaded=False) + t.hidden if t.in_hand or t.empty else t.odds
        t.keeps = t.in_hand and not t.jammed and self.keeps_gun(t)
        # the loaded gun, in hand or in the pack, and what they are worth against it; and whether it has to be used: nobody
        # leaves a quick one behind, and he ran two laps around his own house with thirty rounds on his back
        ready = [g for g in t.guns if not (t.jammed and self.guns.plain(g[1]) in self.guns.plain(s["wielding"]))]
        t.rifle = (*ready[0], self.foes.odds(s, foes + t.strong, t.sides <= 1, loaded=True) + t.hidden) if ready else None
        if t.in_hand and not self.moves:
            self.gun = self.guns.plain(t.guns[0][1])
        # Aug 27: a smoldering stallion, 12 times her strength by the spear, was there within two seconds, so the carbine on her back was
        # not offered and she stood waiting; drawn by hand under its hooves it took five rounds and a few scratches
        t.caught = bool(t.rifle) and not (t.in_hand or t.held or t.choked) and t.rifle[0] >= 3 and t.odds > 2 and \
            t.rifle[2] <= t.odds * .75 and len(t.near) <= 2 and self.foes.pace(foes[0]) >= 1.25 and foes[0]["dist"] <= 6
        t.chased = bool(t.rifle) and t.rifle[2] <= 1.2 and any(
            c["dist"] <= 12 and self.foes.pace(c) > 1.05 for c in foes)
        t.dazed = bool(t.near) and all(len(self.moves) - self.sprayed.get(c["name"], -9) <= 3 for c in foes if c["dist"] <= 6)
        # and while he leaves: no breath left to do it with, or the gun is in his hands and a quick one is upon him
        t.shoots = t.chased or bool(t.rifle) and (t.dazed or t.breath < 1.5 and foes[0]["dist"] <= 12 or
                                                  t.in_hand and not t.jammed and foes[0]["dist"] <= 3 and self.foes.pace(foes[0]) > 1.05)
        t.aims, t.aimed_at = self.guns.aims() if t.in_hand and not t.jammed and not t.crawls else ({}, "")
        # nobody outruns the quick ones, but they can be led away from the rest and fought alone
        t.slow = [c for c in foes if self.foes.pace(c) < 1.25] or foes
        # noise in the open draws ever more of them; whoever stands there until the breath is gone is held and dies.
        # On the move the slow ones fall behind, and the few quick ones are met alone.
        killed = sum(bool(self.DEAD.search(m)) for m in self.news())
        # And once two or three have hold of him no hand is free any more: he goes while they are still a few steps off.
        loud = sum(m.startswith(("shoot", "hold")) for m in self.moves) >= 2 and len(foes) >= 3
        t.crowd = t.sides > 1 and t.breath >= 1.5 and (loud or len(t.near) >= 2 and t.odds > .8)
        t.swarm = t.crowd or t.sides > 1 and len(foes) + killed >= 4 and 1.5 <= t.breath <= 3.5
        self.dents = (self.dents + [((foes[0]["name"], killed), self.body.bars(foes[0]["health"]))])[-11:]  # the next of its kind is another one
        t.futile = len(self.dents) == 11 and len({d[0] for d in self.dents}) == 1 and self.dents[-1][1] >= self.dents[0][1] and \
            sum(m.startswith(("hit", "stab")) for m in self.moves[-10:]) >= 7
        # his own door while there is time for it: hurt, or against too many, that is not weighed against anything
        t.runs = t.breath >= 1.5 and s.get("can_run", True)
        t.tried = self.combat.just_sheltered(s, bool(t.empty or t.spent or self.refuge.plight(s)))
        t.haven = None if t.held or t.tried else self.house.haven(s, foes) or t.runs and self.house.haven(s, foes, True) or None
        t.saved = bool(t.haven) and bool(self.refuge.plight(s) or t.odds > 1)
        t.can_leave = not t.crawls and (not t.pressed or t.swarm or t.futile)
        t.holds = t.sides <= 1 and len(foes) == 1 and t.odds <= 2 and self.body.worst_hp(s) >= 3.5  # alone with one, in a doorway

    def keeps_gun(self, t):
        """Why the loaded gun in his hands is not changed for what he strikes with, or "". For one weak child he put the rifle
        away, 18 rounds in it, took a cleaver that was about to break, and the next soldier was already at the wall."""
        if t.bare > .6:
            return "together they are too much for blows"
        if self.weapon and re.match(self.gear.BREAKING, self.weapon):
            return f"the {self.weapon} is about to break"
        # Aug 22: strength 4, one leg nearly gone, a tough zombie with two bullets in it beside her: the carbine fell, for a pocket knife
        if t.s.get("lowered_stats", {}).get("str", 8) <= 5 or self.body.worst_limb(t.s) <= 1.5:
            return "there is no strength left for blows"
        # Aug 26: a zombie cow with one bar left at arm's length, six rounds, a sure hit: the carbine fell, for the same knife
        if t.near and self.foes.pace(t.near[0]) > 1:
            return f"the {t.near[0]['name']} is upon him, no slower than he is, and the change takes longer than a shot"
        return "more of them are at the walls or close by, out of sight" if self.foes.heard(t.s) else ""

    def lost(self, t):
        """Those that went out of sight a few moves ago, where they were then: a corner does not make them go away."""
        px, py, here = *t.s["pos"][:2], {c["name"] for c in t.foes}
        return [{"name": name, "dx": x - px, "dy": y - py, "dist": max(abs(x - px), abs(y - py)), "pace": pace}
                for name, (move, x, y, pace) in self.met.items() if name not in here and len(self.moves) - move <= 8]

    def noted(self, t, dead=()):
        """Those noted as a danger around here within the last half hour that this fight has not seen: it may have begun anew
        since, or the autopilot was started again. Only the map tile is known, and how quick they are is not."""
        if not self.notes.trips["hazards"] or not self.walking.away(t.s):
            return []
        (px, py), now, known = t.s["pos"][:2], self.sky.hours(t.s), {c["name"] for c in t.foes} | set(self.met)
        return [{"name": h[4], "dx": dx, "dy": dy, "dist": max(abs(dx), abs(dy), 12), "pace": 1.5, "health": "|||||"}
                for h in self.notes.trips["hazards"] if 0 <= now - h[3] < .5 and h[4] not in known and not any(h[4] in m for m in dead)
                for dx, dy in [(h[0] * 24 + 12 - px, h[1] * 24 + 12 - py)]]

    def keep_to(self, t):
        """Only the moves that carry out what was decided for this encounter. Whoever is held gets away by a blow or a shot too."""
        getting_out = self.combat.LEAVING & set(t.options)
        fighting = "hit|stab|zap|wait|approach|narrow" + ("" if t.shoots else "|shoot|hold|draw|reload") + ("" if t.plods else "|carry_on") + ("" if t.near_by else "|take_weapon")
        for k in list(t.options):
            if t.stance == "leave" and getting_out and not t.held and re.match(fighting, k) or \
                    t.stance == "fight" and k == "carry_on" or t.stance == "pass_by" and k != "carry_on":
                del t.options[k]

    def run_then_shoot(self, t, places):
        """The run, and the one good shot at its end if the gun is in his hands; if not, it is drawn next."""
        if not self.house.leave(t.s, places, True):
            return False
        s = self.game.state()
        foes = self.foes.hostiles(s, 15)
        if t.in_hand and foes and foes[0]["dist"] >= 4:
            aims, _at = self.guns.aims()
            if best := max(aims, key=lambda m: aims[m][1], default=None):
                self.guns.shoot(best)
        return True

    def rules(self, t):
        """What the rule would do, most urgent first: the first one that is not None counts."""
        o, odds, afar = t.options, t.odds, self.guns.AFAR.search(t.foes[0]["name"])

        def can(key, when=True):
            return key if key in o and when else None
        yield can("break_free", self.moves[-2:] != ["break_free"] * 2 and (t.choked or t.s["wielding"] == "nothing"))
        yield can("leave_gas", self.moves[-3:] != ["leave_gas"] * 3)
        yield next((k for k in o if k.startswith("spray") and odds > .5), None)
        yield can("shut_door")
        yield can("run_then_shoot")
        # nor does he leave a quick one behind that is upon him: with the loaded rifle in hand it is shot
        yield t.away if t.crowd and not t.held and not (t.aims and t.shoots and t.foes[0]["dist"] <= 3) and self.moves[-3:] != [t.away] * 3 else None
        gun = (odds > .6 or afar or "take_weapon" not in o) and (t.stance != "leave" or t.held or t.shoots)
        sure = max((t.aims[m][1] for m in t.aims if f"shoot_{m.lower()}" in o), default=0) if gun else 0
        if sure >= (30 if afar else self.guns.SURE):
            yield self.guns.best_shot(t.aims, t.foes, o)
        yield can("hold_fire", gun and self.moves[-2:] != ["hold_fire"] * 2)
        if sure >= 30:
            yield self.guns.best_shot(t.aims, t.foes, o)
        yield can("draw_gun", (odds > .6 or afar or t.empty and (odds > .4 or "take_weapon" not in o)) and (t.stance == "fight" or t.shoots))
        yield can("draw_gun", t.vain and odds > .6)
        # with them upon him it is the gun at his side, if blows will not do it
        yield can("draw_side_gun", odds > (.4 if t.empty or t.jammed or all(self.foes.glances(c) for c in t.near) else .8))
        yield can("reload_gun", odds > .6 or afar or t.bare > .6 or "take_weapon" not in o)
        yield can("take_weapon", t.near_by)
        yield t.away if t.stance == "leave" else None
        yield can("take_weapon")
        yield can("to_den", odds > 1)
        yield can("indoors", odds > 1)
        yield can("narrow_place", len(t.foes) > 1 and odds > .5)
        yield can("approach", t.beset and t.stance == "fight" and not t.futile)
        if t.futile or odds > 1 and t.stance != "fight" or t.swarm and self.moves[-3:] != [t.away] * 3 or t.breath < 2 and not t.near:
            yield t.away
        yield can("carry_on", t.foes[0]["dist"] > 8 and (odds <= 1 or self.foes.shied_from(t.foes)))
        yield self.best_hit(t)
        yield can("stab")
        yield from (k for k in ("wait", "approach", t.away, *o) if k in o)

    def best_hit(self, t):
        """The weakest of those that feel it: the hatchet went on the vest of the weakest, a point a blow, and the other two bit him."""
        return min((k for k in t.options if k.startswith("hit")), default=None, key=lambda k: (
            self.foes.glances(t.near[int(k[4:]) - 1]), self.body.bars(t.near[int(k[4:]) - 1]["health"])))

    def still_told(self, t, rule):
        """The blow that stands for what whoever watches decided, as long as it has not got worse since, or None. The answer "hit" once
        held for a single blow; the rule then drew the gun, and the last two rounds were gone."""
        if not self.told or rule in ("break_free", "shut_door"):
            return None
        hp, limb, near = self.told
        if self.body.worst_hp(t.s) <= hp - 1 or self.body.worst_limb(t.s) <= limb - 1 or len(t.near) > near or t.futile:
            self.told = None
        return self.told and self.best_hit(t)

    def choose(self, t):
        """The model picks, by the side of the rule; whoever watches when that is not good enough. @return the move, or None to look again."""
        if t.saved and "indoors" in t.options and not (self.orders and self.orders[0] in t.every):
            return "indoors"
        if "to_den" in t.options and (self.refuge.plight(t.s) or t.odds > 1) and not (self.orders and self.orders[0] in t.every):
            return "to_den"
        rule = next(k for k in self.rules(t) if k)
        text = self.tell(t)
        choice = self.mind.pick("move", text, "Which move is best for the survivor now? Kill what can be "
                                        "beaten without much harm, and get away before it turns bad.", t.options, rule)
        if self.asked_hp is None:
            self.asked_hp = self.body.worst_hp(t.s)
        if self.orders and self.orders[0] in t.every:
            return self.orders.pop(0)
        choice = self.still_told(t, rule) or choice
        if why := self.doubt(t, rule):
            picked, times = self.mind.handback("fight", why, {**t.every, "go": "look again: played by hand meanwhile"}, text, rule)
            self.asked, self.asked_hp = len(self.moves), self.body.worst_hp(self.game.state())
            if picked == "go":
                self.useless.clear()
                return None
            if picked in t.every:  # else there was nobody to ask
                choice, self.orders = picked, [picked] * (times - 1)
                self.told = (self.asked_hp, self.body.worst_limb(t.s), len(t.near)) if picked.startswith("hit") else None
        return choice

    def tell(self, t):
        """The situation in words."""
        s, foes, limb = t.s, t.foes, self.body.worst_limb(t.s)
        return (self.foes.describe(s, foes) + (" A leg is broken: you lie on the ground and can only strike." if t.crawls else
                                               " You are held: a step away first has to break loose." if t.held else "") +
                                              (" You are stunned: until that passes, each step and each blow goes off in a random direction."
                                               if "Stunned" in str(t.s["effects"]) else "") +
                f"\nBy strength, health and breath together the enemies are {t.odds:.1f} times as strong as "
                "the survivor. " + ("A blow takes much breath, and w" if self.gear.heavy else "A blow takes little breath, but w") +
                "ithout breath blows are slow and weak." +
                (" You stand in a narrow place, only one of them can reach you at a time." if t.sides <= 1 else
                 f" They can stand on {t.sides} sides of you; several at once hold and crush" +
                 (f", and then each of the {t.walls} walls beside you presses like one more of them: the air is gone in seconds." if t.walls else ".")) +
                (" In the dark only those within a few steps are seen; more of them are coming." if t.hidden > .3 else "") +
                self.foes.shied_from(foes) +
                (self.guns.worth_a_bullet(s, foes, t.odds, t.guns, t.keeps) if t.guns and any(re.match("shoot|draw", k) for k in t.options) else "") +
                (" Your last ten moves have not lowered its health at all: go on like this and you lose." if t.futile else "") +
                (f" An arm or leg is down to {limb} of 5; broken, it cannot hold or stand." if limb <= 2 else "") +
                (f"\nDecided for this encounter: {self.combat.STANCES[t.stance]}." if t.stance else "") +
                "\nLast moves: " + (", ".join(self.moves[-5:]) or "none") + "." +
                "\nJust happened: " + (" ".join(self.news()[-4:]) or "nothing"))

    def doubt(self, t, rule):
        """Why this move should not be left to the rule or the small model, or None."""
        since, odds = len(self.moves) - self.asked, t.odds
        hp, limb, d = self.body.worst_hp(t.s), self.body.worst_limb(t.s), self.mind.decider
        if hp <= self.asked_hp - 1 and since > 1:
            return f"it goes badly: head or torso went from {self.asked_hp} to {hp} bars, the enemies are {odds:.1f} times as strong as you"
        # one against one in a doorway is the best place there is: asked when health goes, not because of the odds
        if t.holds or odds <= .6 and hp >= 3.5:  # or one way left and an easy one: nothing to decide
            self.combat.cornered = False
        if self.combat.cornered and since > 2:
            self.combat.cornered = False
            return f"to leave was decided, but no way to do that is open: it has come to a fight, and the enemies are {odds:.1f} times as strong as you"
        if t.near and since > 1 and limb <= 1.5 and limb < self.asked_limb:
            self.asked_limb = limb
            return f"an arm or leg is about to break: {limb} of 5 bars, the enemies are {odds:.1f} times as strong as you"
        if t.near and not t.in_hand and "shut_door" not in t.options and (blow := self.foes.blow_seconds(t.s)) >= self.asked_blow:
            self.asked_blow = 2 * blow
            return f"his arms hardly obey: one blow takes {blow:.0f} seconds now, and they strike all the while; the enemies are {odds:.1f} times as strong as you"
        if since < 6:
            return None
        if t.breaking:
            return f"the {t.foes[0]['name']} {t.foes[0]['dist']} m away is beating its way into the house; that breaks sooner or later, and the noise draws others"
        gone = [m for m in self.moves[-8:] if m in self.AWAY]
        if len(gone) >= 5 and odds > .6 and t.foes[0]["dist"] <= 3:
            return f"{len(gone)} of the last {len(self.moves[-8:])} moves went away from them, and the {t.foes[0]['name']} is {t.foes[0]['dist']} m off: " \
                "they are not shaken off like this"
        if len(gone) >= 3 and odds > .6 and t.breath < 1.5 and t.foes[0]["dist"] <= 8:
            return f"no breath left to get away with, and the {t.foes[0]['name']} is {t.foes[0]['dist']} m off"
        if t.futile and since >= 10:
            return "the last ten moves have not lowered its health at all"
        if odds > max(1.3, 1.25 * self.asked_odds) and t.near and not t.away and not t.holds and \
                not {"shut_door", "to_den", "indoors", "narrow_place"} & set(t.options):
            self.asked_odds = odds
            return f"they are {odds:.1f} times as strong and there is no way out"
        if not self.told and d.said and d.said.split("_")[0] != rule.split("_")[0] and d.sure < d.UNSURE and \
                (odds > .8 and (t.near or odds > 1.3) or hp < 2.5):
            return f"unclear: the rule says {rule}, the model {d.said} but only {d.sure:.0%} sure, the enemies are {odds:.1f} times as strong as you"
        if len(self.moves) in (60, 120, 200, 300):
            return f"{len(self.moves)} moves and it goes on"
        return None

    def make(self, t, choice):
        """Make that move, and note what it came to."""
        s = t.s
        if choice.startswith("spray"):
            self.sprayed[t.near[int(choice[6:]) - 1]["name"]] = len(self.moves) - 1
        if t.held and self.mine is None:
            self.mine = self.loose.carried()
        done = t.calls[choice]()
        if choice == "go_home":
            self.came_nearer(s["pos"])
        if (torn := sum("something comes loose" in m for m in self.news())) > self.torn:
            before, self.torn, self.mine = self.mine, torn, self.loose.carried()
            self.loose.fell(before or {}, self.mine, s["pos"])
        if t.held and choice in self.walking.WALKS:  # broke loose or tried to, that took the turn, unless the clock stood still
            now = self.game.ask("state")
            done = any(now.get(k) != s.get(k) for k in ("time", "since_start", "pos"))
        with open(self.notes.state_dir / "moves.log", "a") as f:  # to see afterwards what each move came to
            self.game.trace.note(f"fight: {choice}, {'done' if done is None else done}")
            f.write(f"{s['time']} {s['pos'][:2]} {choice} {done} " + " ".join(
                f"{c['name']}{c['dx']:+d}{c['dy']:+d}" for c in t.foes[:5]) + f" | {s['stamina']} | {self.walking.refused}\n")
        self.walking.refused = ""
        if done is False:
            self.useless.add(choice)
            self.unarmed |= choice == "take_weapon" and not t.held
        else:
            self.useless.clear()
        self.combat.turns_fought += 1

    def wrap_up(self):
        """Nobody is near any more: count the dead, take the weapon and the bags up again, see to the wounds."""
        moves, trips = self.moves, self.notes.trips
        if moves and self.last > 8 and moves[-1] in self.walking.WALKS and set(moves) <= {"wait", *self.walking.WALKS}:
            self.combat.shied = [*self.combat.shied, (self.nearest, self.last)]
        dead = [m for m in self.news() if self.DEAD.search(m)]
        if any(re.search(self.house.SHUT_OUT, m, re.I) for m in dead):
            trips.pop("stalked", None)
        self.combat.killed += len(dead)
        self.air.off_the_fire()
        s = self.game.state()
        here = s["pos"]
        if dead:
            self.combat.felled.append((self.sky.hours(s), here))
        names = {m[1] for d in dead for m in [re.search(r"[Tt]he ([a-z ]+?) (?:dies|is destroyed)", d)] if m}
        gone = [h for h in trips["hazards"] if h[4] in names and max(abs(h[i] - here[i] // 24) for i in (0, 1)) <= 2]
        if gone:  # it was still told as a danger weeks after its death
            trips["hazards"] = [h for h in trips["hazards"] if h not in gone]
            self.notes.trips_file.write_text(json.dumps(trips))
        if moves:
            self.game.say("fight: " + "; ".join(dead[:6]) + " (" + ", ".join(f"{k} {moves.count(k)}x" for k in dict.fromkeys(moves)) + ")")
            if not self.foes.hostiles(self.game.state(), 3):
                self.air.clear_out()
            held = self.game.state()["wielding"]
            if self.weapon and not re.search(self.gear.BROKEN, held) and self.guns.plain(held) != self.guns.plain(self.weapon):
                self.gear.recover(self.weapon)
                self.gear.against = None
            if self.gun and not self.foes.hostiles(self.game.state(), 15) and self.gun in [self.guns.plain(name) for n, name in self.guns.at_hand() if n >= self.gear.ENOUGH] \
                    and self.guns.plain(self.game.state()["wielding"]) != self.gun:
                # put away for a shrieker, it was still in the pack when the soldier came
                self.gear.wield(self.gun)
            stuck = next((name for _n, name in self.guns.at_hand() if self.jammed(name)), None) if any(map(self.guns.JAM.search, self.news())) else None
            self.body.treat()
            if stuck and not self.foes.hostiles(self.game.state(), 25) and self.gear.wield(stuck):
                self.guns.unjam(stuck)
                if self.weapon:
                    self.gear.wield(self.weapon)
            if dead:
                self.combat.weighed = 0  # the noise has called others, and he is the worse for it: what was "go on" before is asked anew
            if dead and not self.foes.hostiles(self.game.state(), 15):
                self.combat.search_the_dead()
        if self.bags and not self.foes.quick(self.game.state()):
            self.loose.fetch(self.bags, self.bags_at)
        if self.torn and not self.foes.hostiles(self.game.state(), 12) and (e := self.loose.near(self.game.state(), (TORN,))):
            self.loose.settle(e)

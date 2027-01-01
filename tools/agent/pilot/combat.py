"""Fights, from the first sight of an enemy to the last blow."""
import json
import re

from .guard import unguarded
from .part import Died, Part, Stop
from .skills import skill
from .tables import GUN, danger_of


class Combat(Part):
    """Fights, from the first sight of an enemy to the last blow."""

    STANCES = {"fight": "stand and fight them here, until they are dead or it turns bad",
               "leave": "no fight: get away from them, or put a door or distance between",
               "pass_by": "take no notice of them and go on with the errand, keeping an eye on them"}
    LEAVING = {"over_fence", "walk_away", "run_away", "go_home", "indoors", "shut_door"}
    STEPS = {(0, -1): "UP", (1, -1): "RIGHTUP", (1, 0): "RIGHT", (1, 1): "RIGHTDOWN", (0, 1): "DOWN",
             (-1, 1): "LEFTDOWN", (-1, 0): "LEFT", (-1, -1): "LEFTUP", (0, 0): "pause"}

    def start(self):
        self.held_pass = False  # in a doorway, with a single enemy
        self.cornered = False
        self.facing = None  # the encounter that was last decided: who, how strong, and what to do about it
        self.holds = set()  # furniture that did not break
        self.aim = ""  # where the survivor is going, for whoever decides what to do about the enemies on the way
        self.held_up = 0
        self.bound = None  # the place he is on the way to
        self.held_at = (0, 0, 0)  # where the count of being held up began
        self.shied = []  # (name, metres) of those he turned back from on this way, and that did not come after him
        self.weighed = 0  # the odds at which it was last decided to go on
        self.asked_limb = 5
        self.killed = 0
        self.lost = None  # the weapon last reported as knocked away
        self.sheltered = -99  # the hour when he last went indoors from a fight
        self.told = 0  # odds at the last hand-back
        self.useless = 0  # blows in a row that did no harm
        self.turns_fought = 0

    @skill("fight [TILES]")
    @unguarded
    def fight(self, within=20):
        """Whoever fights indoors in the dark hits little: there the light is on for as long as it lasts."""
        dark = not self.gear.torch
        try:
            return self.fight_on(within)
        finally:
            if dark and self.gear.torch:
                self.gear.flashlight(False)

    def fight_on(self, within):
        """The decider picks every move, out of those that are possible right now."""
        lamp = False
        first = len(self.game.messages)
        moves, useless = [], set()
        armed = True  # until the bags were searched for a loaded gun
        unarmed = False  # there is no weapon that these hands can hold
        weapon = None
        bags, bags_at = [], None
        lurking, unseen = False, 0
        gas = "tear gas sprayer" in " ".join(self.game.ask("inv tear").get("inventory", []))
        stunner = "stun gun" in " ".join(self.game.ask("inv stun gun").get("inventory", []))
        sprayed = {}  # name: the turn it got the gas
        ignored, last = 0, 99  # waits in a row in which nothing came closer
        orders = []  # the next moves, as answered by whoever watches
        asked, asked_hp = -9, None  # the move of the last such question, and the health then
        self.asked_limb = self.body.worst_limb(self.game.state())
        dents = []  # health of the nearest one, turn by turn: blows that change nothing are given up
        for _ in range(400):
            s = self.game.state()
            foes = sorted(self.foes.hostiles(s), key=lambda c: c["dist"])
            if not foes and lurking and unseen < 15:  # darts out of sight between its bites, and comes back
                unseen += 1
                self.game.do("act pause")
                continue
            if not foes or foes[0]["dist"] > within:
                break
            if not lamp and not self.gear.torch and not s["outside"] and foes[0]["dist"] <= 6 and self.sky.dark(s, -0.5):
                lamp = True
                self.gear.flashlight(True)
                continue
            lurking, unseen = foes[0]["dist"] <= 4 and self.foes.pace(foes[0]) >= 1.25, 0
            self.foes.stalked(s)
            closer, last, nearest = foes[0]["dist"] < last, foes[0]["dist"], foes[0]["name"]
            ignored = ignored + 1 if moves[-1:] == ["wait"] and not closer else 0
            # far off it has not noticed us; nearer, water or a fence is between us, if it stays put that long
            if ignored >= (3 if last > 8 else 8) and last > 1 and self.body.bars(s["stamina"]) >= 4:
                self.game.say(f"left alone: {foes[0]['name']} {last} m away does not come")
                self.foes.guarded(s, foes[0])
                if bags:
                    self.looting.fetch(bags, bags_at, min(12, last - 1))
                return "alone"
            if s["wielding"] != "nothing":
                weapon = weapon or s["wielding"]
            elif weapon and not unarmed and moves[-1:] != ["take_weapon"]:
                if self.lost != weapon:
                    self.game.say(f"the {weapon} is out of our hands: " + " ".join(self.game.messages[-3:])[:200])
                self.lost = weapon
            # not for one far off: most never come, and the bags must be fetched again
            # and not for one a step or two away: it takes hold while the hands are at the straps
            if bags_at is None and not {"break_free", *self.walking.WALKS} & set(moves) and 3 <= foes[0]["dist"] <= 7 and (foes[0]["dist"] - 1) / max(.1, self.foes.pace(foes[0])) >= 2:
                bags_at = s["pos"]
                if bags := self.gear.lighten():
                    continue
            if foes[0]["dist"] <= 5 and s["wielding"] != "nothing" and not re.search(GUN, s["wielding"], re.I):
                self.gear.suit(foes)
            near = [c for c in foes if c["dist"] <= 1]
            crawls = any("leg" in k and self.body.bars(v) == 0 for k, v in s["hp"].items())  # getting up only fails
            gripped = set(re.findall(r"Grabbed \(([\w ]+)\)", str(s["effects"])))
            held = crawls or "Grabbed" in str(s["effects"])
            # a held hand drops the weapon and a held head gets no air; any step or pause tries to break loose
            choked = not crawls and any(re.search("hand|arm|head", g) for g in gripped)
            pressed = self.house.pressed(foes)
            sides, gap = self.house.narrow(s, foes)
            self.held_pass = sides <= 1 and len(foes) == 1
            hidden = self.foes.unseen(s, foes)
            odds, breath = self.foes.odds(s, foes, sides <= 1) + hidden, self.body.bars(s["stamina"])
            options, act, near_by = {}, {}, False

            def offer(key, text, call):
                if key not in useless:
                    options[key], act[key] = text, call
            for i, c in enumerate(near):
                offer(f"hit_{i + 1}", f"strike the {c['name']} next to you, its health is "
                      f"{self.body.bars(c['health'])} of 5", lambda c=c: self.strike(c))
            for i, c in enumerate(near if gas else []):
                if re.search(self.foes.BREATHES, c["name"], re.I) and len(moves) - sprayed.get(c["name"], -9) > 5:
                    offer(f"spray_{i + 1}", f"tear gas in the face of the {c['name']}: it loses five seconds and may go "
                          "blind, for two seconds of yours", lambda c=c: self.guns.spray(c))
            for i, c in enumerate(near if stunner else []):
                if self.foes.shrugged.get(c["name"], 0) >= 2 or re.search(self.foes.ARMORED, c["name"], re.I):
                    offer(f"zap_{i + 1}", f"the stun gun on the {c['name']}: armor that shrugs off blows does not help it, "
                          "and it is stunned for a moment; often misses when hands are clumsy from pain", lambda c=c: self.guns.zap(c))
            if held and not crawls:
                tries = [m for m in self.game.messages[first:] if re.search(r"^You (try to )?break the grab", m)]
                lost = sum("but fail" in m for m in tries)
                offer("break_free", "spend a turn to break loose from what holds you" +
                      (f", which failed {lost} of {len(tries)} times in this fight" if tries else ", it works two times in five") +
                      ("; they are faster and take hold again at once" if any(self.foes.pace(c) >= 1.25 for c in near) else "") +
                      "; blows are possible while held; held hands can drop the weapon and a held head gets no air",
                      lambda: self.game.do("act pause")["ok"])
            guns = self.guns.guns() if armed and foes[0]["dist"] <= 15 else []
            armed = bool(guns) or foes[0]["dist"] > 15
            in_hand = bool(guns) and self.guns.plain(guns[0][1]) in self.guns.plain(s["wielding"])
            aims, aimed_at = self.guns.aims() if in_hand and not crawls else ({}, "")
            best_aim = max((a[1] for a in aims.values()), default=0)
            for mode, (cost, chance, words) in sorted(aims.items(), key=lambda a: a[1]):
                if chance >= 5:
                    offer(f"shoot_{mode.lower()}", f"fire the {guns[0][1]} at the {aimed_at or foes[0]['name']}, {cost / max(30, s['speed']):.1f} "
                          f"seconds with the aiming, {chance}% to hit ({words}); {guns[0][0]} rounds left; the bang is heard far around",
                          lambda mode=mode: self.guns.shoot(mode))
            if guns and not in_hand and not near and not held and not crawls and foes[0]["dist"] >= 3 and \
                    (foes[0]["dist"] - 1) / max(.1, self.foes.pace(foes[0])) >= 3:
                offer("draw_gun", f"take the {guns[0][1]} in hand, {guns[0][0]} rounds in it, to shoot while they come"
                      f"{'' if s['wielding'] == 'nothing' else '; what is in hand now is put away or laid down here'}", lambda: self.gear.wield(guns[0][1]))
            if in_hand and weapon and self.guns.plain(weapon) != self.guns.plain(s["wielding"]) and not held and "take_weapon" not in useless and \
                    self.game.ask(f"look 1 {self.guns.plain(weapon)}").get("items"):
                near_by = True
                offer("take_weapon", f"put the gun away and take up your {weapon}, it lies at your feet: the better one when they are next to "
                      "you; whoever walks off leaves it behind", lambda: self.gear.wield(self.guns.plain(weapon)))
            elif s["wielding"] == "nothing" and not unarmed:
                near_by = bool(weapon and self.game.ask(f"look 1 {weapon}").get("items"))
                offer("take_weapon", f"spend a turn to pick up your own {weapon}, it lies at your feet; whoever walks "
                      "off leaves it behind" if near_by else
                      "spend a turn to take up a weapon, bare hands do little", self.gear.arm)
            if not near:
                offer("wait", "stand still, turned to them, and strike when they come; it cannot be outrun" if pressed else
                      "stand still to catch breath and let them come, so that the first blow is yours",
                      lambda: self.game.wait(foes))
                if (2 < foes[0]["dist"] <= 12 or ignored > 2) and not crawls:  # at 2 m, waiting gives the first blow and climbs no window
                    offer("approach", f"walk up to the {foes[0]['name']}, {foes[0]['dist']} m away",
                          lambda: self.game.do(f"goto {foes[0]['dx']} {foes[0]['dy']} 1 3")["ok"])
            if not crawls and gap:
                offer("narrow_place", f"{gap[0]} steps to a narrow place where only one of them can reach you at a "
                      "time", lambda: self.walking.steps_to(s, gap[1:], 15))
            if all(re.search(self.house.SHUT_OUT, c["name"], re.I) for c in foes[:3]) and (door := self.house.open_door(s, foes)):
                offer("shut_door", "shut the open door next to you, with all of them on the other side: they cannot open "
                      "doors", lambda: not self.house.shut(*door))
            elif not crawls and pressed and any(re.search(self.house.SHUT_OUT, c["name"]) for c in foes) and \
                    not 0 <= self.sky.hours(s) - self.sheltered < .5 and \
                    (door := self.house.shelter(s)):
                offer("indoors", f"{door[0]} steps through a door, and shut it: it cannot open doors",
                      lambda: self.house.go_in(*door[1:]))
            if not crawls and not held and not near and foes[0]["dist"] <= 20 and (fence := self.walking.fence_out(s, foes)):
                offer("over_fence", f"{fence[0]} steps to a chain link fence and climb it, some five seconds in all: most of the "
                      "dead cannot climb, they have to break it or go around, and it gives a long lead",
                      lambda: self.walking.climb_over(*fence[1:]))
            # nobody outruns the quick ones, but they can be led away from the rest and fought alone
            slow = [c for c in foes if self.foes.pace(c) < 1.25] or foes
            quick = [c for c in foes if c not in slow]
            # noise in the open draws ever more of them; whoever stands there until the breath is gone is held and dies.
            # On the move the slow ones fall behind, and the few quick ones are met alone.
            met = len(foes) + sum(bool(re.search(r"\bdies\b|kill|destroy", m)) for m in self.game.messages[first:])
            swarm = sides > 1 and met >= 4 and 1.5 <= breath <= 3.5
            dents = (dents + [((foes[0]["name"], met - len(foes)), self.body.bars(foes[0]["health"]))])[-11:]  # the next of its kind is another one
            futile = len(dents) == 11 and len({d[0] for d in dents}) == 1 and dents[-1][1] >= dents[0][1] and \
                sum(m.startswith("hit") for m in moves[-10:]) >= 7
            if not crawls and (not pressed or swarm or futile):
                places = self.house.way_out(s, slow)
                home = self.notes.base_tile()
                if home and home[2] == s["pos"][2] and 3 < max(
                        abs(home[0] - s["pos"][0]), abs(home[1] - s["pos"][1])) <= 200 and \
                        self.foes.ahead_of(slow, *(max(-6, min(6, home[i] - s["pos"][i])) for i in (0, 1))) > 0:
                    offer("go_home", f"ten steps toward the house, {max(abs(home[0] - s['pos'][0]), abs(home[1] - s['pos'][1]))} "
                          "m away; its walls and doors slow them down, few can reach you there at once",
                          lambda: self.walking.steps_home(s, home, breath >= 2.5 and (foes[0]["dist"] <= 8 or any(
                              self.foes.pace(c) >= 1.25 or "feral" in c["name"] for c in foes if c["dist"] <= 30))))
                if places:
                    offer("walk_away", f"six steps away at a walk, ending {places[0][0]:.0f} m ahead of {'the slow ones' if quick else 'them'}; "
                          "breath comes back slowly" + (f"; the {close[0]['name']} keeps up with a walk and takes hold again"
                                                        if (close := [c for c in foes if c["dist"] <= 3 and self.foes.pace(c) >= .6]) else ""),
                          lambda: self.house.leave(s, places))
                fast = self.house.way_out(s, slow, True) if breath >= 1.5 and s.get("can_run", True) else []
                if fast:
                    offer("run_away", f"six steps away at a run, ending {fast[0][0]:.0f} m ahead of them; "
                          "costs breath", lambda: self.house.leave(s, fast, True))
            if self.aim and foes[0]["dist"] > 6 and not held and not crawls and not self.body.sore_abroad(s):
                offer("carry_on", f"take no further notice of them and go on {self.aim}", lambda: True)
            stance, fresh = self.encounter(s, foes, options, odds) if options else (None, False)
            # what crawls is passed by on the way out: for it, the errand is not broken off at the front door
            plods = bool(self.aim) and not re.search(r"\b(home|house)\b", self.aim) and all(self.foes.pace(c) < .5 for c in foes)
            if fresh:  # the answer may have taken a while, and moves by hand
                continue
            every = dict(options)
            getting_out = self.LEAVING & set(options)
            for k in list(options):
                if stance == "leave" and getting_out and re.match("hit|zap|shoot|draw|wait|approach|narrow" + (
                        "" if plods else "|carry_on") + ("" if near_by else "|take_weapon"), k) or \
                        stance == "fight" and k == "carry_on" or stance == "pass_by" and k != "carry_on":
                    del options[k]
            if not options and self.mind.breaker:
                self.mind.handback("fight", "no move left that has not just failed", {"go": "look again, all moves are open"},
                              self.foes.describe(s, foes))
                useless.clear()
                continue
            if not options:  # nothing left to try but what failed before
                raise Stop(f"no move left: {self.foes.describe(s, foes)}")
            away = next((k for k in (("carry_on", "walk_away") if plods else ()) + ("go_home", "walk_away", "run_away")
                         if k in options), None)
            hits = [k for k in options if k.startswith("hit")]
            weakest = min(hits, default=None, key=lambda k: self.body.bars(near[int(k[4:]) - 1]["health"]))
            gassed = next((k for k in options if k.startswith("spray")), None)
            rule = ("break_free" if "break_free" in options and moves[-2:] != ["break_free"] * 2 and
                    (choked or s["wielding"] == "nothing") else
                    gassed if gassed and odds > .5 else
                    "shut_door" if "shut_door" in options else
                    self.guns.best_shot(aims, foes, options) if any(k.startswith("shoot") for k in options) and (odds > .6 or self.guns.AFAR.search(foes[0]["name"])) and best_aim >= 30 and stance != "leave" else
                    "draw_gun" if "draw_gun" in options and (odds > .8 or self.guns.AFAR.search(foes[0]["name"])) and stance == "fight" else
                    "take_weapon" if near_by and "take_weapon" in options else
                    away if away and stance == "leave" else
                    "take_weapon" if "take_weapon" in options else
                    "indoors" if "indoors" in options and odds > 1 else
                    "narrow_place" if "narrow_place" in options and len(foes) > 1 and odds > .5 else
                    away if away and (futile or odds > 1 and stance != "fight" or swarm and moves[-3:] != [away] * 3 or (breath < 2 and not near)) else
                    "carry_on" if "carry_on" in options and foes[0]["dist"] > 8 and (odds <= 1 or self.foes.shied_from(foes)) else
                    weakest or next(k for k in ("wait", "approach", away, *options) if k in options))
            text = (self.foes.describe(s, foes) + (" A leg is broken: you lie on the ground and can only strike." if crawls else
                                              " You are held: a step away first has to break loose." if held else "") +
                    f"\nBy strength, health and breath together the enemies are {odds:.1f} times as strong as "
                    "the survivor. " + ("A blow takes much breath, and w" if self.gear.heavy else "A blow takes little breath, but w") +
                    "ithout breath blows are slow and weak." +
                    (" You stand in a narrow place, only one of them can reach you at a time." if sides <= 1 else
                     f" They can stand on {sides} sides of you; several at once hold and crush.") +
                    (" In the dark only those within a few steps are seen; more of them are coming." if hidden > .3 else "") +
                    self.foes.shied_from(foes) +
                    (self.guns.worth_a_bullet(s, foes, odds, guns) if guns and any(re.match("shoot|draw", k) for k in options) else "") +
                    (" Your last ten moves have not lowered its health at all: go on like this and you lose." if futile else "") +
                    (f" An arm or leg is down to {self.body.worst_limb(s)} of 5; broken, it cannot hold or stand."
                     if self.body.worst_limb(s) <= 2 else "") +
                    (f"\nDecided for this encounter: {self.STANCES[stance]}." if stance else "") +
                    "\nLast moves: " + (", ".join(moves[-5:]) or "none") + "." +
                    "\nJust happened: " + (" ".join(self.game.messages[max(first, len(self.game.messages) - 4):]) or "nothing"))
            choice = self.mind.decider.pick("move", text, "Which move is best for the survivor now? Kill what can be "
                                       "beaten without much harm, and get away before it turns bad.", options, rule)
            if asked_hp is None:
                asked_hp = self.body.worst_hp(s)
            if orders and orders[0] in every:
                choice = orders.pop(0)
            elif why := self.doubt(s, options, rule, odds, breath, moves, asked, asked_hp, futile, away, near):
                picked, times = self.mind.handback("fight", why, {**every, "go": "look again: played by hand meanwhile"}, text, rule)
                asked, asked_hp = len(moves), self.body.worst_hp(self.game.state())
                if picked == "go":
                    useless.clear()
                    continue
                if picked in every:  # else there was nobody to ask
                    choice, orders = picked, [picked] * (times - 1)
            if choice.startswith("spray"):
                sprayed[near[int(choice[6:]) - 1]["name"]] = len(moves)
            moves.append(choice)
            if choice == "carry_on":
                if bags:
                    self.looting.fetch(bags, bags_at, 5)
                return "alone"
            done = act[choice]()
            if held and choice in self.walking.WALKS:  # broke loose or tried to, that took the turn, unless the clock stood still
                now = self.game.ask("state")
                done = any(now.get(k) != s.get(k) for k in ("time", "since_start", "pos"))
            with open(self.notes.state_dir / "moves.log", "a") as f:  # to see afterwards what each move came to
                f.write(f"{s['time']} {s['pos'][:2]} {choice} {done} " + " ".join(
                    f"{c['name']}{c['dx']:+d}{c['dy']:+d}" for c in foes[:5]) + f" | {s['stamina']} | {self.walking.refused}\n")
            self.walking.refused = ""
            if done is False:
                useless.add(choice)
                unarmed |= choice == "take_weapon" and not held
            else:
                useless.clear()
            self.turns_fought += 1
        else:
            self.mind.handback("fight", "this fight does not end", {"go": "leave this fight and carry on"})
            raise Stop("this fight does not end")
        if moves and last > 8 and moves[-1] in self.walking.WALKS and set(moves) <= {"wait", *self.walking.WALKS}:
            self.shied = [*self.shied, (nearest, last)]
        dead = [m for m in self.game.messages[first:] if re.search(r"\bdies\b|kill|destroy", m)]
        if any(re.search(self.house.SHUT_OUT, m, re.I) for m in dead):
            self.notes.trips.pop("stalked", None)
        self.killed += len(dead)
        here = self.game.state()["pos"]
        names = {m[1] for d in dead for m in [re.search(r"[Tt]he ([a-z ]+?) (?:dies|is destroyed)", d)] if m}
        gone = [h for h in self.notes.trips["hazards"] if h[4] in names and max(abs(h[i] - here[i] // 24) for i in (0, 1)) <= 2]
        if gone:  # it was still told as a danger weeks after its death
            self.notes.trips["hazards"] = [h for h in self.notes.trips["hazards"] if h not in gone]
            self.notes.trips_file.write_text(json.dumps(self.notes.trips))
        if moves:
            self.game.say("fight: " + "; ".join(dead[:6]) + " (" + ", ".join(
                f"{k} {moves.count(k)}x" for k in dict.fromkeys(moves)) + ")")
            if weapon and not re.search(self.gear.BROKEN, self.game.state()["wielding"]) and \
                    self.guns.plain(self.game.state()["wielding"]) != self.guns.plain(weapon):
                self.gear.recover(weapon)
                self.gear.against = None
            self.body.treat()
            if dead and not self.foes.hostiles(self.game.state(), 15):
                self.search_the_dead()
        if bags:
            self.looting.fetch(bags, bags_at)

    def encounter(self, s, foes, options, odds):
        """What to do about those that came into view is for the decider, and when it is unsure for whoever watches, never for
        a rule; the moves after that only carry it out. Asked again when others turn up, or when it gets worse.
        As one question of three, for among six moves its voice for leaving was split over three of them.
        Gives back (the stance, whether it was decided just now)."""
        ways = [w for w, yes in (
            ("fight", any(re.match("hit|zap|shoot|draw|wait|approach|narrow", k) for k in options)),
            ("leave", self.LEAVING & set(options)), ("pass_by", "carry_on" in options)) if yes]
        names, hp, now, m = {c["name"] for c in foes[:8]}, self.body.worst_hp(s), self.sky.hours(s), self.facing
        if m and 0 <= now - m["at"] < .25 and names <= m["names"] and m["stance"] in ways and \
                odds <= max(.5, 1.3 * m["odds"]) and hp > m["hp"] - 1:
            m["at"] = now
            return m["stance"], False
        if len(ways) < 2:
            if m and m["stance"] == "leave" and ways == ["fight"] and 0 <= now - m["at"] < .25:
                self.cornered = True  # to leave was decided, and no way is left to do it
            return (ways or [None])[0], False
        rule = "leave" if odds > 1 and "leave" in ways else "pass_by" if "pass_by" in ways and foes[0]["dist"] > 8 else \
            "fight" if "fight" in ways else ways[0]
        told = {}
        at_home = not self.walking.away(s)
        if at_home and odds <= .5 and "fight" in ways and len(foes) <= 2:
            # he ran for days from a crawler in its cocoon in his own corridor, a tenth of his strength
            rule, told["fight"] = "fight", "; it is at his own house, much weaker than he is, and it will still be there tomorrow, " \
                "stronger if it is changing or pupating"
            told["leave"] = "; there is nowhere better to go than this house"
        if "pass_by" in ways:  # what each of them means for the way he is on
            told.setdefault("leave", "; the errand waits or is given up")
            if all(self.foes.pace(c) <= .8 for c in foes):
                told["pass_by"] = "; all of them are slower than the survivor and fall behind"
            if any(re.search(self.foes.SHOOTS, c["name"], re.I) for c in foes):
                told["pass_by"] = "; no way to be left alone: one of them hits from afar whoever it sees"
        quick = [c for c in foes if self.foes.pace(c) > 1.05 and c["dist"] <= 25 and danger_of(c["name"]) >= .3]
        if quick and "leave" in ways:  # two raptors bit him in the back all the way home, while the crowd had long fallen behind
            who = " and ".join(sorted({c["name"] for c in quick}))
            slow = min((c["dist"] for c in foes if c not in quick), default=99)
            told["leave"] = told.get("leave", "") + f"; the {who} is faster than the survivor and bites from behind all the way"
            told["fight"] = f"; the {who} alone would be {self.foes.odds(s, quick):.1f} times as strong as the survivor" + \
                (f", the others are {slow} m off" if slow < 99 else "")
        stance = self.mind.judge(
            "encounter", self.foes.describe(s, foes) + f"\nBy strength, health and breath together the enemies are {odds:.1f} times "
            "as strong as the survivor." + self.foes.shied_from(foes) + (f" The errand: {self.aim}." if "pass_by" in ways else "") +
            (f" An arm or leg is down to {self.body.worst_limb(s)} of 5; broken, it cannot hold or stand." if self.body.worst_limb(s) <= 2 else "") +
            "\nJust happened: " + (" ".join(self.game.messages[-3:]) or "nothing"),
            "An encounter: what should the survivor do about these enemies? Fight what can be beaten without much harm, leave "
            "before what is too strong, and do not spend breath on what is no threat to the errand.",
            {w: self.STANCES[w] + told.get(w, "") for w in ways}, rule, grave=odds > 1.4 and rule == "leave")
        s, self.cornered = self.game.state(), False  # decided anew: what was decided before no longer counts
        self.facing = {"names": names | {c["name"] for c in self.foes.hostiles(s)}, "odds": odds, "hp": self.body.worst_hp(s), "at": self.sky.hours(s), "stance": stance}
        self.game.say(f"encounter: {', '.join(sorted(names))}, {foes[0]['dist']} m, {odds:.1f} times as strong as us: {stance} "
                 f"(model {self.mind.decider.said} {self.mind.decider.sure:.0%})")
        if odds > 1:
            self.foes.beware(s, foes)
        return stance, True

    def doubt(self, s, options, rule, odds, breath, moves, asked, asked_hp, futile, away, near):
        """Why this move should not be left to the rule or the small model, or None."""
        since = len(moves) - asked
        hp, d = self.body.worst_hp(s), self.mind.decider
        if hp <= asked_hp - 1 and since > 1:
            return f"it goes badly: head or torso went from {asked_hp} to {hp} bars, the enemies are {odds:.1f} times as strong as you"
        # one against one in a doorway is the best place there is: asked when health goes, not because of the odds
        holds = self.held_pass and odds <= 2 and hp >= 3.5
        if holds:
            self.cornered = False
        if self.cornered and odds <= .6 and hp >= 3.5:  # one way left and an easy one: nothing to decide
            self.cornered = False
        if self.cornered and since > 2:
            self.cornered = False
            return f"to leave was decided, but no way to do that is open: it has come to a fight, and the enemies are {odds:.1f} times as strong as you"
        limb = self.body.worst_limb(s)
        if near and since > 1 and limb <= 1.5 and limb < self.asked_limb:
            self.asked_limb = limb
            return f"an arm or leg is about to break: {limb} of 5 bars, the enemies are {odds:.1f} times as strong as you"
        if since < 6:
            return None
        if futile and since >= 10:
            return "the last ten moves have not lowered its health at all"
        self.told = self.told if asked >= 0 else 0  # odds at the last hand-back: ask again only when they got worse
        if odds > max(1.3, 1.25 * self.told) and near and not away and not holds and \
                not {"shut_door", "indoors", "narrow_place"} & set(options):
            self.told = odds
            return f"they are {odds:.1f} times as strong and there is no way out"
        if d.said and d.said.split("_")[0] != rule.split("_")[0] and d.sure < d.UNSURE and \
                (odds > .8 and (near or odds > 1.3) or hp < 2.5):
            return f"unclear: the rule says {rule}, the model {d.said} but only {d.sure:.0%} sure, the enemies are {odds:.1f} times as strong as you"
        if len(moves) in (60, 120, 200, 300):
            return f"{len(moves)} moves and it goes on"
        return None

    def search_the_dead(self):
        """What the fallen carried: a weapon or armour among their clothes is worth the look."""
        look = self.game.do("look 5 corpse")
        cx, cy, _z = look["center"]
        fresh = {(cx + i["dx"], cy + i["dy"]) for i in look["items"]} - self.gear.frisked
        for x, y in sorted(fresh, key=lambda a: max(abs(a[0] - cx), abs(a[1] - cy)))[:6]:
            if not self.game.do(f"goto @{x},{y} 1")["ok"] or self.foes.hostiles(self.game.state(), 10):
                continue
            self.gear.frisked.add((x, y))
            look = self.game.do("look 1 corpse")
            cx, cy, _z = look["center"]
            names = [n for i in look["items"] if (cx + i["dx"], cy + i["dy"]) == (x, y) for n in i.get("inside", [])]
            names = [self.foes.short(n) for n in names if self.looting.worth(n) >= 8]
            if names:
                r = self.game.do(f"take @{x},{y} " + ", ".join(names))
                self.game.say("on the dead: " + ", ".join(m.split("pick up: ")[1] for m in r.get("messages", []) if "pick up:" in m))

    def strike(self, foe):
        before = len(self.game.messages)
        self.blow(foe)
        for m in self.game.messages[before:]:  # what this weapon does to them is learnt by using it
            if m.startswith("You ") and foe["name"] in m and \
                    not re.match(r"You (punch|kick|elbow|knee|headbutt|bite|slap|jab|claw)", m):  # fists prove nothing
                self.useless = self.useless + 1 if "no damage" in m else 0
                if self.gear.against is True or re.search(self.gear.BROKEN, self.game.last["wielding"] if self.game.last else ""):
                    continue
                self.foes.shrugged[foe["name"]] = max(0, self.foes.shrugged.get(foe["name"], 0) + (1 if "no damage" in m else -1))

    def blow(self, foe):
        r = self.game.ask("act " + self.STEPS[foe["dx"], foe["dy"]])
        if r.get("category") == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
            self.game.do("act YES")  # "will take a long time": out of breath, but it is next to us
        else:
            self.game.messages += [m for m in r.get("messages", []) if "safe mode" not in m]

    def clear_way(self, s):
        """An animal that means no harm stops every walk as long as it stands there. Small ones are food."""
        beside = [c for c in s.get("creatures", []) if c["dist"] <= 1 and not c.get("dz") and c["attitude"] != "hostile"
                  and (c["dx"], c["dy"]) in self.STEPS]
        for c in beside:
            if not re.search(self.foes.PREY, c["name"], re.I):
                continue
            for _ in range(12):
                now = [d for d in self.game.state()["creatures"] if d["name"] == c["name"] and d["dist"] <= 1 and (d["dx"], d["dy"]) in self.STEPS]
                if not now:
                    break
                self.strike(now[0])
            r = self.game.ask(f"take corpse of a {c['name']}")
            self.game.say(f"killed a {c['name']}" + (", taken along" if r["ok"] else ""))
            return True
        if beside:
            self.game.do("act pause")  # it walks on by itself
        return bool(beside)

    def turn_back_from(self, s, foes):
        """Not on against such odds, and remember where that was."""
        if self.sky.dark(s) and not s.get("lit_at_night"):  # those in far lamplight cannot see into the dark
            foes = [c for c in foes if c["dist"] <= 12]
        odds = self.foes.odds(s, foes)
        if odds <= .6:
            self.weighed = 0
            return
        if odds <= 1.25 * self.weighed:  # thought over already, and it has not got worse
            return
        x, y, _z = s["pos"]
        near = min(foes, key=lambda c: c["dist"])
        at = [(x + near["dx"]) // 24, (y + near["dy"]) // 24]
        home = self.notes.base_tile() or s["pos"]
        far = max(abs(home[i] - s["pos"][i]) for i in (0, 1))
        options = {"turn_back": f"give up this errand and walk the {far} tiles home; what is faster than us follows",
                   "walk_on": "keep to the way, and fight what comes close"}
        if at != [x // 24, y // 24]:
            options["go_around"] = "walk on, but in a wide circle around them"
        fast = [c["name"] for c in foes if self.foes.pace(c) >= 1.25]
        choice = self.mind.judge("way", f"{self.foes.describe(s, foes)} Together they are {odds:.1f} times as strong as the survivor "
                            f"in the open (1 is an even fight). Faster than the survivor: {', '.join(fast) or 'none of them'}. "
                            f"{'It is dark, few see farther than 3 tiles.' if self.sky.dark(s) else 'It is light, they see far.'} "
                            f"Food at home: {self.kitchen.food_left()} portions.",
                            "Enemies near the way. What should the survivor do to come home alive and not with empty hands?",
                            options, "turn_back" if odds > self.body.TOO_MANY else "walk_on", grave=odds > 2 * self.body.TOO_MANY)
        self.weighed = odds
        if choice in ("walk_on", "go_around"):  # decided: not asked again as an encounter at the next step
            self.facing = {"names": {c["name"] for c in foes}, "odds": odds, "hp": self.body.worst_hp(s), "at": self.sky.hours(s), "stance": "pass_by"}
        if choice == "walk_on":
            return
        self.notes.trips["hazards"].append([*at, round(sum(danger_of(c["name"]) * self.body.bars(c["health"]) / 5 for c in foes), 1), round(self.sky.hours(s), 2),
                                     near["name"]])
        if choice == "go_around":
            self.notes.mark()
            return
        self.weighed = 0
        raise Stop(f"too many on the way: {self.foes.describe(s, foes)}")

    def delayed(self, s, target, place=None):
        """The same way, and again something kept him from it: whether that is still worth it is not for the code to say."""
        if (place or target) != self.bound:  # the place itself: "from here" reads differently at every step
            self.bound, self.held_up, self.shied, self.held_at = place or target, 0, [], s["pos"]
        self.aim = target
        if len(self.shied) >= 3 and "(home)" not in target:  # not home, where each such step is on the way; the decider has said it three times: setting out once more only overrules it
            names = ", ".join(dict.fromkeys(name for name, _d in self.shied))
            foes = self.foes.hostiles(s, 20)
            if self.errands.chosen and self.mind.handback(
                    "trip", f"turned back {len(self.shied)} times from {names} on the way {target}, a trip that was chosen",
                    {"go": "go on and pass them by at a distance", "home": "give it up, home"}, self.foes.describe(s, foes), "home")[0] == "go":
                self.facing = {"names": {c["name"] for c in foes} | {name for name, _d in self.shied}, "odds": self.foes.odds(s, foes) if foes else .5,
                               "hp": self.body.worst_hp(s), "at": self.sky.hours(s), "stance": "pass_by"}
                self.shied = []
                return
            self.bound = None
            raise Stop(f"gave up the way {target}: turned back {len(self.shied)} times from {names}")
        if max(abs(a - b) for a, b in zip(s["pos"], self.held_at)) >= 12:  # he does get on, if in short stretches
            self.held_up, self.held_at = 0, s["pos"]
        self.held_up += 1
        if self.held_up % 8 == 0:
            picked, _times = self.mind.handback("trip", f"held up for the {self.held_up}th time on the way {target}",
                                           {"go": "go on trying", "home": "give it up, home"}, self.foes.describe(s, self.foes.hostiles(s, 20)), "go")
            if picked == "home":
                raise Stop("given up, too much in the way")

    @unguarded
    def hunt(self, target, times=3):
        """Thin out what roams near the house: go and be seen, then meet them one by one in the doorway.
        @p target counts in steps from the store. True if nobody is left there."""
        for _ in range(times):
            self.body.needs()
            self.gear.stash()
            self.body.rest(60, 4.5, False)
            if bad := self.body.unfit(self.game.state()):
                raise Stop(f"no hunting, {bad}")
            x, y, _z = self.notes.base_tile() or self.game.state()["pos"]
            dx, dy = (int(n) for n in target.split())
            foes, stuck = [], 0
            for i in range(1, 9):
                s = self.game.state()
                if foes := self.foes.hostiles(s, 32):
                    break
                self.game.do(f"goto @{x + dx * i // 8},{y + dy * i // 8} 1 40")
                stuck = stuck + 1 if self.game.state()["pos"] == s["pos"] else 0
                if stuck == 3:
                    break
            foes = foes or self.foes.hostiles(self.game.state(), 32)
            if not foes:
                x, y, _z = self.game.state()["pos"]
                self.foes.quiet(x // 24, y // 24)
                self.game.say(f"nobody there, map tile {x // 24},{y // 24}")
                return True
            self.game.say(f"seen: {self.foes.describe(self.game.state(), foes)}")
            self.doorway()
        return False

    @unguarded
    def doorway(self):
        """Call them, go back to the doorway and fight what follows there."""
        x, y, _z = self.game.state()["pos"]
        before = self.killed
        post = self.notes.base_tile() if not self.notes.post_file.exists() else json.loads(self.notes.post_file.read_text())

        def too_quick():
            return any(re.search(self.house.SHUT_OUT, c["name"]) for c in self.foes.hostiles(self.game.state(), 45))
        if too_quick():
            return self.house.shut_out(post)
        self.yell()
        for _step in range(20):
            s = self.game.state()
            if s["pos"] == post:
                break
            if self.foes.hostiles(s, 1) or self.house.pressed(self.foes.hostiles(s)):
                self.fight(8)
            elif not self.walking.steps_to(s, post, 15):
                break
        for waited in range(24):
            if too_quick() and not self.foes.hostiles(self.game.state(), 3):
                self.house.shut_out(post)
                break
            if self.foes.hostiles(self.game.state(), 12):
                self.fight(12)
                continue
            if waited in (0, 8):
                self.yell()
            elif waited > 12 and not self.foes.hostiles(self.game.state(), 45):
                break
            self.game.do("act pause 5")
        self.notes.tame(x // 24, y // 24, 1.5 * (self.killed - before))
        s = self.game.state()
        self.game.say(f"killed {self.killed - before}; after it: {self.foes.describe(s, self.foes.hostiles(s))}")

    @skill("siege")
    @unguarded
    def siege(self):
        """By day: call them to the open door of the house, and fight them one at a time from inside it."""
        if not self.notes.post_file.exists():
            return False
        x, y, _z = json.loads(self.notes.post_file.read_text())
        self.game.say("calling them to the door")
        before = self.killed
        self.game.do(f"goto @{x},{y}")
        for door in self.notes.trips.get("doors", []):
            if abs(door[0] - x) + abs(door[1] - y) == 1:
                self.game.do(f"goto @{door[0]},{door[1]}")  # walking into it opens it
        self.doorway()
        self.body.treat()
        self.pulp(12)
        self.house.to_den()
        return self.killed > before

    def thin_out(self):
        """By day: lure the nearest of what is known to roam within four map tiles to the door of the house.
        What blocks every way out is beaten there one by one, never where it was met."""
        home = [p // 24 for p in self.notes.base_tile()[:2]]
        now, bad = self.sky.hours(self.game.state()), {}
        for h in self.notes.trips["hazards"]:
            bad[h[0], h[1]] = bad.get((h[0], h[1]), 0) + self.kitchen.left(h, now)
        near = sorted((max(abs(x - home[0]), abs(y - home[1])), -n, x, y) for (x, y), n in bad.items() if n >= 2)
        for dist, n, x, y in near:
            if not 1 <= dist <= 4 or any(max(abs(x - cx), abs(y - cy)) < 1 and now - when < 48
                                         for cx, cy, when in self.notes.trips.get("lured", [])):
                continue
            said = "; ".join(self.places.hazard_text(h, now) for h in self.notes.trips["hazards"] if (h[0], h[1]) == (x, y) and self.kitchen.left(h, now) > 0)
            if self.mind.judge("lure", self.house.about(self.game.state()) + f" {dist} map tiles from home were met: {said}.",
                          "Should the survivor walk there now, be seen on purpose and lead them to the door to fight there one by one?",
                          {"lure": "go and lure them: what is killed makes the next trips safer, but it costs breath, food and wounds, "
                                   "and what runs faster catches the survivor on the way",
                           "rest": "stay in the house and heal"}, "rest", grave=True) != "lure":
                return True  # thought over for these two hours
            self.game.say(f"--- {self.game.state()['time']}: luring what roams at ({x - home[0]:+d},{y - home[1]:+d}), danger {-n:.0f}")
            self.notes.trips.setdefault("lured", []).append([x, y, round(now)])
            self.notes.trips_file.write_text(json.dumps(self.notes.trips))
            self.notes.keep_save()
            try:
                before = self.killed
                if not self.hunt(f"{(x - home[0]) * 24} {(y - home[1]) * 24}", 1):
                    self.notes.tame(x, y, 6 * (self.killed - before))
            except Died:
                raise
            except Stop as why:
                self.game.say(f"cut short: {why}")
            self.house.home()
            self.body.treat()
            self.pulp(12)
            return True
        return False

    def next_hunt(self, clock):
        """Hunt toward the best place that is not quiet yet."""
        home = [p // 24 for p in self.notes.base_tile()[:2]]
        now = self.sky.hours(self.game.state())
        for _v, name, x, y, dist, risk in self.places.options():
            dx, dy = x - home[0], y - home[1]
            for far in range(2, 1 + min(dist, 4)):  # nearest first
                at = [home[0] + round(dx * far / dist), home[1] + round(dy * far / dist)]
                if any(max(abs(at[0] - cx), abs(at[1] - cy)) < 1 and now - when < 36
                       for cx, cy, when in self.notes.trips.get("cleared", [])):
                    continue
                self.game.say(f"--- {clock}: hunting toward the {name} ({dx:+d},{dy:+d}), risk {risk:.1f}")
                if self.hunt(f"{(at[0] - home[0]) * 24} {(at[1] - home[1]) * 24}", 1):
                    self.notes.trips["cleared"].append([*at, round(now)])
                return True
        self.game.say("nothing left to hunt or to visit")
        return False

    @unguarded
    def yell(self):
        self.game.ask("act chat")
        self.game.messages += self.game.ask("pick 0").get("messages", [])

    @skill("pulp [TILES]")
    @unguarded
    def pulp(self, radius=12):
        """Smash the corpses around, or they get up again."""
        failed = {}
        while True:
            look = self.game.do(f"look {radius} corpse of")
            cx, cy, _z = look["center"]
            todo = [(max(abs(i["dx"]), abs(i["dy"])), (cx + i["dx"], cy + i["dy"]))
                    for i in look["items"]
                    if any(re.search("zombie|skelet|zombear|amalgam", n) and "pulped" not in n for n in i["names"])]
            todo = [t for t in todo if failed.get(t[1], 0) < 3]
            if not todo:
                break
            at = min(todo)[1]
            self.body.rest(20, 3, False)
            r = self.game.do(f"goto @{at[0]},{at[1]}")
            if r["ok"] and "stopped" not in r:
                self.game.ask("act smash")
                self.days.activity("act pause")
            failed[at] = failed.get(at, 0) + 1
        if failed:
            self.game.say(f"pulped the corpses on {len(failed)} tiles")

    def obituary(self):
        """Mark where he died as a place to keep away from, with what stood there."""
        s = self.game.last
        if not s:
            return
        x, y = (p // 24 for p in s["pos"][:2])
        foes = self.foes.hostiles(s, 12)
        # by night only the nearest of them were in sight
        self.notes.trips["hazards"].append([x, y, max(25, round(2 * self.foes.danger(foes), 1)), round(self.sky.hours(s), 2), "died here"])
        self.game.say(f"at map tile {x},{y}: {self.foes.describe(s, foes)}")

    @skill("hunt DX DY")
    def hunt_skill(self, dx, dy):
        """Draw what roams there, in steps from the store, to the doorway and fight it there."""
        self.hunt(f"{dx} {dy}")

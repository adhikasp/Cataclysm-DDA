"""All the moves there are in a fight, one function each. A new one is written here and nowhere else.

Each is given the fight @p f and this turn of it @p t, and yields (key, text, call) for as often as the move is possible right
now: the text is what whoever decides gets to read, the call makes the move and returns False when it came to nothing.
Which move the rule would pick is said in `Fight.rules`; without a line there, a move is only ever picked by the model or by hand.
"""
import re

from pilot.tables import BURSTS

MOVES = []


def move(possible):
    MOVES.append(possible)
    return possible


def seconds_off(f, t):
    """Steps of the survivor before the nearest one is there."""
    return (t.foes[0]["dist"] - 1) / max(.1, f.foes.pace(t.foes[0]))


@move
def hit(f, t):
    blow = f.foes.blow_seconds(t.s) if t.near else 0
    for i, c in enumerate(t.near):
        yield f"hit_{i + 1}", f"strike the {c['name']} next to you, its health is {f.body.bars(c['health'])} of 5" + \
            ("; with the gun as a club, which does little" if t.in_hand or t.empty else "") + \
            ("; what is in hand does it no harm" if c.get("harm", 9) < 1 else
             "; blows with what is in hand hardly hurt it" if f.foes.glances(c) else "") + \
            (f"; one blow takes {blow:.0f} seconds now, and they strike all the while" if blow >= 2.5 else ""), \
            lambda c=c: f.combat.strike(c)


@move
def stab(f, t):
    """A long weapon strikes first, and goes through the mesh of a fence where nothing can strike back."""
    c, reach = t.foes[0], t.s.get("reach", 1)
    if not t.near and 1 < c["dist"] <= reach and not c.get("dz"):
        yield "stab", f"stab the {c['name']} from {c['dist']} steps away, before it can strike back; goes through a fence or " \
            f"a broken window too; its health is {f.body.bars(c['health'])} of 5", lambda: f.combat.stab(c)


@move
def spray(f, t):
    # never under a roof: it hangs there for minutes, and in his den of two tiles it was he who choked in it
    for i, c in enumerate(t.near if f.gas and t.s["outside"] else []):
        if re.search(f.foes.BREATHES, c["name"], re.I) and len(f.moves) - f.sprayed.get(c["name"], -9) > 5:
            yield f"spray_{i + 1}", f"tear gas in the face of the {c['name']}: for two seconds of yours it is stunned and mostly blind, often for a minute; the gas stays there for minutes, and whoever steps into it coughs and goes blind too", \
                lambda c=c: f.guns.spray(c)


@move
def leave_gas(f, t):
    if t.foul and not t.held:
        yield "leave_gas", "a few steps out of the gas you stand in: every breath of it takes your sight, your wind and most of your turns; " \
            "those beside you strike after you", lambda: f.air.leave(4)


@move
def zap(f, t):
    for i, c in enumerate(t.near if f.stunner and not f.guns.drained else []):
        armored = f.foes.shrugged.get(c["name"], 0) >= 2 or re.search(f.foes.ARMORED, c["name"], re.I)
        if armored or t.in_hand or t.empty or t.s["wielding"] == "nothing":
            yield f"zap_{i + 1}", f"the stun gun on the {c['name']}: " + ("armor that shrugs off blows does not help it, and" if armored else
                                                                          "does more than what is in hand now does as a club;") + " it is stunned for a moment; " \
                f"some {200 / max(30, t.s['speed']):.0f} seconds a try, and it often misses when hands are clumsy from pain", lambda c=c: f.guns.zap(c)


@move
def break_free(f, t):
    if t.held and not t.crawls:
        tries = [m for m in f.news() if re.search(r"^You (try to )?break the grab", m)]
        lost = sum("but fail" in m for m in tries)
        yield "break_free", "spend a turn to break loose from what holds you" + \
            (f", which failed {lost} of {len(tries)} times in this fight" if tries else ", it works two times in five") + \
            ("; they are faster and take hold again at once" if any(f.foes.pace(c) >= 1.25 for c in t.near) else "") + \
            "; blows are possible while held; held hands can drop the weapon and a held head gets no air", \
            lambda: f.game.do("act pause")["ok"]


@move
def shoot(f, t):
    for mode, (cost, chance, words) in sorted(t.aims.items(), key=lambda a: a[1]):
        if chance >= 5:
            yield f"shoot_{mode.lower()}", f"fire the {t.guns[0][1]} at the {t.aimed_at or t.foes[0]['name']}, {cost / max(30, t.s['speed']):.1f} " \
                f"seconds with the aiming, {chance}% to hit ({words}); {t.guns[0][0]} rounds left; " \
                + ("quiet, and the arrow can often be used again" if f.guns.QUIET.search(t.guns[0][1]) else "the bang is heard far around") \
                + (f"; {len(t.near)} of them in reach have that long to take hold of the arms: with both held the gun falls to the ground; the first blow spoils the aim, and then he fires as he is"
                   if t.near and cost > 150 else "") \
                + (f"; the {t.near[0]['name']} is all but dead, and this is quicker than any way out of its reach"
                   if t.near and cost <= 150 and chance >= 70 and f.body.bars(t.near[0]["health"]) <= 2 else ""), \
                lambda mode=mode: f.guns.shoot(mode)


@move
def run_then_shoot(f, t):
    """What bursts is not shot at arm's length: a few steps at a run first, for none of them keeps up with that."""
    first = t.foes[0]
    if BURSTS.search(first["name"]) and first["dist"] <= 3 and t.rifle and not t.crawls and t.breath >= 2 and t.s.get("can_run", True) and \
            f.foes.pace(first) < 1.25 and f.moves[-3:].count("run_then_shoot") < 2 and \
            not any(c["dist"] <= 8 and f.foes.pace(c) >= .9 for c in t.foes[1:]) and \
            (places := f.house.not_past(t.s, first, f.house.way_out(t.s, [first], True, t.foes[1:] + f.lost(t)))):
        yield "run_then_shoot", ("break loose and " if t.held else "") + f"run six steps from the {first['name']}, which is slower than a run, then turn " \
            f"and fire the {t.rifle[1]} at it from there, {t.rifle[0]} rounds: it bursts where it harms nobody; costs breath, and the bang is heard far around", \
            lambda: f.run_then_shoot(t, places)


@move
def hold_fire(f, t):
    if t.aims and not t.near and not t.held and not t.crawls and seconds_off(f, t) <= 20 and not f.guns.QUIET.search(t.guns[0][1]):
        burst = t.guns[0][0] >= 4 and (t.odds > .8 or len([c for c in t.foes if c["dist"] <= 5]) > 1)
        want = f.guns.BURST if burst else f.guns.SURE
        yield "hold_fire", f"keep the {t.guns[0][1]} on the nearest and fire only when at least {want} of 100 rounds would hit " \
            f"(now {max(a[1] for a in t.aims.values())} at {t.foes[0]['dist']} m, and better with every step it comes nearer): " \
            f"{'a burst' if burst else 'one shot'}, so few rounds and few bangs", lambda: f.guns.hold(burst, f.foes.pace(t.foes[0]))


@move
def draw_gun(f, t):
    ready = [g for g in t.guns if f.guns.plain(g[1]) not in f.guns.plain(t.s["wielding"])] if t.in_hand or t.jammed else t.guns
    # once put away it stays away: else gun and bar change places for as long as the enemy keeps off
    if t.rifle and t.rifle[2] > 8:  # a hulking horror shrugs the bullets off, and the seconds are all he has
        return
    if ready and "take_weapon" not in f.moves and (not t.in_hand or t.jammed) and (t.vain or not t.held) and not t.crawls and \
            (t.dazed or t.vain or t.caught or not t.near and t.foes[0]["dist"] >= 2 and seconds_off(f, t) >= 2):
        rounds, gun = ready[0]
        when = "while the gas has them blind" if t.dazed else "at arm's length: blows with what is in hand do them no harm" if t.vain else \
            f"the {t.foes[0]['name']}: it cannot be outrun, and blows will not do it" if t.caught else "while they come"
        yield "draw_gun", f"take the {gun} in hand, {rounds} rounds in it, to shoot {when}" \
            f"{'' if t.s['wielding'] == 'nothing' else '; what is in hand now is put away or laid down here'}", lambda: f.gear.wield(gun)


@move
def draw_side_gun(f, t):
    """Aug 6: three of them upon him, the rifle empty, then a hatchet that did the armoured one no harm, and thirteen rounds in the
    holster at his side all the while. It is the one weapon that is in hand within a second."""
    ready = [g for g in t.guns if f.guns.SHORT.search(g[1]) and f.guns.plain(g[1]) not in f.guns.plain(t.s["wielding"])]
    if ready and t.near and not t.crawls and not t.dazed and (not t.in_hand or t.jammed) and "draw_side_gun" not in f.moves[-4:]:
        rounds, gun = ready[0]
        yield "draw_side_gun", f"pull the {gun}, {rounds} rounds in it, and shoot them at arm's length" \
            f"{'' if t.s['wielding'] == 'nothing' else '; what is in hand now falls to the floor'}; each bang is heard far around", \
            lambda: f.gear.wield(gun)


@move
def reload_gun(f, t):
    """Two rounds were left, eighteen in the vest, and he spent the same four seconds on taking the cleaver in hand."""
    if t.crawls or t.jammed or not (spare := f.guns.spare(t.s["wielding"])) or spare[1] >= 4:
        return
    gun, inside, most = spare
    yield "reload_gun", f"put the fuller magazine into the {gun}, {most} rounds in place of {inside}, some {240 / max(30, t.s['speed']):.0f} seconds: " \
        "no longer than changing to another weapon" + ("; they strike meanwhile" if t.near else ""), lambda: f.guns.change(gun)


@move
def take_weapon(f, t):
    plain = f.guns.plain
    if t.keeps or t.in_hand and not t.jammed and t.near and "draw_side_gun" in f.moves:
        return  # the change is a turn with neither hand free, and the next one needs the gun
    # held, the change is worth it only for a gun without rounds: its blows take as long and do nothing
    if (t.in_hand or t.empty) and f.weapon and plain(f.weapon) != plain(t.s["wielding"]) and (t.empty or not t.held) and \
            "take_weapon" not in f.useless:
        t.near_by = bool(f.game.ask(f"look 1 {plain(f.weapon)}").get("items"))
        if t.near_by or f.gear.carried(plain(f.weapon)):
            yield "take_weapon", f"put the gun away and take up your {f.weapon}" + (
                ", it lies at your feet: the better one when they are next to you; whoever walks off leaves it behind" if t.near_by else
                " again: the better one when they are next to you"), lambda: f.gear.wield(plain(f.weapon))
    elif t.s["wielding"] == "nothing" and not f.unarmed:
        t.near_by = bool(f.weapon and f.game.ask(f"look 1 {f.weapon}").get("items"))
        yield "take_weapon", f"spend a turn to pick up your own {f.weapon}, it lies at your feet; whoever walks off leaves it behind" \
            if t.near_by else "spend a turn to take up a weapon, bare hands do little", f.gear.arm


@move
def wait(f, t):
    if not t.near and not (t.beset and t.foes[0]["dist"] > 2):
        yield "wait", "stand still, turned to them, and strike when they come; it cannot be outrun" if t.pressed else \
            "stand still to catch breath and let them come, so that the first blow is yours", lambda: f.game.wait(t.foes)


@move
def approach(f, t):
    c = t.foes[0]
    # where only one can reach him he lets them come: behind his own window he "walked up" to a zombie, which meant out of it
    if t.sides == 1 and f.ignored <= 2 and not f.guns.AFAR.search(c["name"]):
        return
    if not t.near and (2 < c["dist"] <= (24 if t.beset else 12) or f.ignored > 2) and not t.crawls:  # at 2 m, waiting gives the first blow and climbs no window
        yield "approach", f"walk up to the {c['name']}, {c['dist']} m away" + (
            f", and help {' and '.join(t.beset)}, who has it upon them" if t.beset else ""), lambda: f.game.do(f"goto {c['dx']} {c['dy']} 1 3")["ok"]


@move
def narrow_place(f, t):
    if t.gap and not t.crawls:
        yield "narrow_place", f"{t.gap[0]} steps to a narrow place where only one of them can reach you at a time", \
            lambda: f.walking.press_on(t.gap[1:], 15)


def run_for(t):
    """How many steps off a door may be that he makes for. In the open that is as far as the breath carries with one bar of it left
    over: seven steps were looked at, he ran on past house after house to nowhere, and at the end of his breath they had him."""
    return max(7, min(28, int((t.breath - 1) * 15))) if t.s["outside"] and t.runs else 7


@move
def to_den(f, t):
    """Down (or up) the stairs to the den, from inside the house. Aug 27: a zombie cow at the open west door, the stairs four steps
    behind her, and the only door offered was the one to the street: she ran out, shut it behind her, and the cow came around."""
    if not t.held and not t.crawls and not t.tried and (way := f.house.stairs_to_den(t.s, t.foes, t.runs)):
        n, at, up = way
        yield "to_den", f"{n} steps to the stairs, {'up' if up > 0 else 'down'} to the den, and shut its door, before any of them is at the stairs", \
            lambda: f.house.flee_to_den(at, up, n + 3, t.runs)


@move
def behind_a_door(f, t):
    shut_out = f.house.SHUT_OUT
    if all(re.search(shut_out, c["name"], re.I) for c in t.foes[:3]) and (door := f.house.open_door(t.s, t.foes)):
        yield "shut_door", "shut the open door next to you, with all of them on the other side: they cannot open doors", \
            lambda: not f.house.shut(*door)
    elif t.haven:
        n, door, behind = t.haven
        yield "indoors", f"{n} steps to the door of your own house, in, and shut it behind you before any of them is there", \
            lambda: f.house.go_in(door, behind, n + 3, t.runs)
    elif "to_den" in t.options:
        return
    elif not t.crawls and t.pressed and any(re.search(shut_out, c["name"]) for c in t.foes) and \
            not t.tried and (door := f.house.shelter(t.s)):
        yield "indoors", f"{door[0]} steps through a door, and shut it: it cannot open doors", lambda: f.house.go_in(*door[1:])
    elif not t.crawls and not t.held and not t.near and t.foes[0]["dist"] <= 15 and (t.odds > .8 or f.body.worst_hp(t.s) < 3 or t.spent) and \
            (t.spent or not t.tried) and (door := f.house.hideout(t.s, t.foes, t.runs, run_for(t))):
        yield "indoors", "the last rounds are in the gun and no fuller magazine is left: " * t.spent + \
            f"{door[0]} steps through a door, and shut it before they are there: they have to beat it in, which gives time to aim, " \
            "to load and to see to wounds; often they lose sight and stay away", lambda: f.house.go_in(door[1], door[2], door[0] + 3, t.runs)


@move
def hide(f, t):
    """In a dark house, unseen by them: most see three metres at night, and go by. The way home led past them, twice to his death."""
    if t.held or t.crawls or t.s["outside"] or t.foes[0]["dist"] < 7 or not f.sky.dark(t.s) or f.hidden >= 6:
        return
    yield "hide", "stay in this dark building: light off, doors shut, out of their sight, and wait until they have gone by", \
        lambda: f.house.hide(f, t)


@move
def over_fence(f, t):
    if not t.crawls and not t.held and not t.near and t.foes[0]["dist"] <= 20 and (fence := f.walking.fence_out(t.s, t.foes)):
        yield "over_fence", f"{fence[0]} steps to a chain link fence and climb it, some five seconds in all: most of the " \
            "dead cannot climb, they have to break it or go around, and it gives a long lead", lambda: f.walking.climb_over(*fence[1:])


ROUND = 20  # steps around a crowd, without coming nearer to the house, that will do


@move
def go_home(f, t):
    home, pos = f.notes.base_tile(), t.s["pos"]
    if not t.can_leave or not home or home[2] != pos[2]:
        return
    far = max(abs(home[0] - pos[0]), abs(home[1] - pos[1]))
    if far <= 12 and not t.s["outside"]:
        return  # he is in it: twelve times he went "home" from one room to the next, with five of them behind him
    if 3 < far <= 200:
        run = t.breath >= 2.5 and (t.foes[0]["dist"] <= 8 or any(
            f.foes.pace(c) >= 1.25 or "feral" in c["name"] for c in t.foes if c["dist"] <= 30))
        way, near = f.walking.way_home(t.s, home, t.foes, run)
        if not way or near < min(2, t.foes[0]["dist"] - 1.5):
            return  # every way leads into their arms
        best, vain = f.homeward
        if vain >= ROUND and min(max(abs(pos[0] + x - home[0]), abs(pos[1] + y - home[1])) for x, y in way) >= best:
            return  # the crowd stands between: he ran "home" thirty times, in a wide arc around it, until his breath was gone
        yield "go_home", f"ten steps toward the house, {far} m away, around all enemies known of, " + \
            (f"though the last {vain} steps that way have brought him no nearer than {best} m, " if vain >= ROUND / 2 else "") + \
            (f"none nearer than {near:.0f} m on it" if near < 30 else "none near it") + \
            "; its walls and doors slow them down, few can reach you there at once", lambda: f.walking.steps_home(t.s, home, run, way)


def has_door(f, t):
    """Under his own roof, with a door he can have shut before they are there: then six steps to somewhere are no way out. He ran from
    one room of the open house to the next, and they came in behind him."""
    return not t.s["outside"] and not f.walking.away(t.s) and bool({"indoors", "shut_door", "to_den"} & set(t.options))


@move
def walk_away(f, t):
    if has_door(f, t):
        return
    if t.can_leave and (places := f.house.way_out(t.s, t.slow + f.lost(t), past=t.foes + f.lost(t))):
        close = [c for c in t.foes if c["dist"] <= 3 and f.foes.pace(c) >= .6]
        if t.breath >= 1.5 and t.s.get("can_run", True) and any(c["dist"] <= 1 and f.foes.pace(c) >= .9 for c in close):
            return  # at his heels from the first step on, and holds him at the second: at a run or not at all
        yield "walk_away", f"six steps away at a walk, ending {places[0][0]:.0f} m ahead of {'the slow ones' if len(t.slow) < len(t.foes) else 'them'}; " \
            "breath comes back slowly" + (f"; the {close[0]['name']} keeps up with a walk and takes hold again" if close else ""), \
            lambda: f.house.leave(t.s, places)


def after_him(f, t):
    """Those a run has to get away from, or None if it does not. A dog 29 m off and a horror that a companion had by the
    throat left him no way but to stand there and wait; from what is far too strong a run that only holds the distance is good enough."""
    mates = f.people.mates(t.s)
    busy = [c for c in t.foes if c["dist"] > 1 and any(max(abs(c["dx"] - m["dx"]), abs(c["dy"] - m["dy"])) <= 1 for m in mates)]
    near = [c for c in t.foes if c["dist"] <= 15 and c not in busy]
    fast = 2.05 if t.odds > 3 and all(c["dist"] >= 4 for c in near) else 1.9
    return (near or busy or t.foes) if all(f.foes.pace(c) < fast for c in near) else None


@move
def run_away(f, t):
    if has_door(f, t):
        return
    if t.can_leave and t.breath >= 1.5 and t.s.get("can_run", True) and (places := f.house.way_out(t.s, t.slow + f.lost(t), True, t.foes + f.lost(t))):
        yield "run_away", f"six steps away at a run, ending {places[0][0]:.0f} m ahead of them; costs breath" + \
            ("" if t.s["outside"] else "; six steps rarely lead out of a building, and they know where you went in"), \
            lambda: f.house.leave(t.s, places, True)
    elif not t.can_leave and not t.crawls and not t.held and t.breath >= 3 and t.s.get("can_run", True) and \
            (after := after_him(f, t)) is not None and \
            (places := f.house.way_out(t.s, after + f.lost(t), True, [c for c in t.foes if c not in after] + f.lost(t))):
        yield "run_away", f"six steps away at a run, ending {places[0][0]:.0f} m ahead: at a run even these are " \
            f"{'slower' if all(f.foes.pace(c) < 1.9 for c in after) else 'hardly faster or are held up by a companion'}, for as " \
            f"long as the breath lasts, some {t.breath * 15:.0f} steps, and out of sight they soon give up", \
            lambda: f.house.leave(t.s, places, True)


@move
def carry_on(f, t):
    """Ends the fight, see `Fight.turn`."""
    if t.breaking:
        yield "carry_on", "let it hammer on the house and go back to work; it is asked again in a quarter of an hour", lambda: True
    elif f.combat.aim and t.foes[0]["dist"] > 6 and not t.held and not t.crawls and not f.body.sore_abroad(t.s):
        yield "carry_on", f"take no further notice of them and go on {f.combat.aim}", lambda: True

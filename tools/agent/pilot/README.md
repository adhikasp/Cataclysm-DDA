# The pilot

Plays Cataclysm: DDA through the agent interface, many turns per command: `cdda-agent auto SKILL ...`,
`cdda-agent auto campaign 24` for a whole day. `cdda-agent auto help` lists the skills.

It only knows what a player can see. What it does not know how to decide, it asks.

## How it decides what to do

**The day is a list of states** (`days.py`), the most urgent first. A state says why it is wanted now, or nothing, and
does one piece of work. The loop (`machine.py`) takes the first one that is wanted; when something came of it, it starts
again from the top. So whatever grows urgent meanwhile comes first by itself, and no state has to think of the others.

    no home yet (before any day)      Homeless
    acid or fire under his feet       Burning: off it before anything else, in the middle of a fight too
    gas on his tile, or blinded       BadAir: out of it and the door shut on it, before anything else is done or asked; no walk leads back in
                                      until it is gone, and while it hangs in his home he waits in clean air
    enemies about, not in the den     Hiding: there first, before he counts, packs or is asked anything; also when fights at his own door keep coming
    out of breath, thirsty            Breath, Parched
    out for what another one wanted   Outing
    the house cannot be held          Untenable: asked before he lies down to heal in it; on to Homeless, which a fight does not end
    something lies in a doorway       Threshold: dragged out while it is quiet, before he lies down behind a door that does not shut
    the den lacks food or water       Provisions: carried there from the store while it is quiet, for the hours he cannot leave it
    blows at the den by day           Hammered
    a noise that goes on for hours    Pounding
    dry, and somebody was just heard  Listening: whether he keeps still for an hour before he opens the den for water
    undressed, things lying about     Undressed, Leftovers
    on a walk in the dark             NightEyes: goggles on the helmet and lit (before each leg, like the two above)
    too heavy to walk or fight well   Overloaded
    away from home, laden             Homeward, Laden
    hurt, hungry                      Hurt, Hungry
    daily care and housekeeping       one Chore each
    work and trips                    StayIn, Errand, Siege, Unready, Trip
    free time                         rest(): sleep, eat, learn, wait

A state that gets nowhere three times within an hour is left alone for half an hour. If it is a *vital* one, nothing
below it may go on either: then somebody is asked.

**What may be done from a state is a list of its own** (`may`, kinds in `may.py`), and `Game.ask`, the one channel to the
game, refuses everything else; `cdda-agent why` shows it as `✗ Hurt may not go there`. Looking, menus, doors, eating,
seeing to wounds and striking at what stands beside him are free everywhere. Of states inside each other every one has to
allow it. Given by hand, with no state at work, nothing is refused.

**Behind the shut door** is such a place too, whatever the state: with groans or blows near the house in the last minutes, or
a hunter about, no walk leads out of the den (`refuge.behind_door`, asked by the same channel), whichever errand wants it.
The same holds for one hardly able to walk whose house stands open, in the dark and as long as anybody hostile was in sight of it in the last hour and a half, unless what he lacks does stand at the store
(`refuge.open_house`).
A fight, a fire, an enemy within reach, or leave given for food or water opens it.

**Blows at that door by day** are a matter of their own (`Hammered`): left alone they go on for hours and draw others, and at
dusk a crowd stands there. Once an hour it is asked whether he answers the door (`combat.answer_door`): from the tile behind it,
one at a time, and shut again when he is hurt or when the last rounds are in the gun (`guns.spent`). With those he does not open it
at all, and in any fight near the den "indoors" is then one of the moves.

**A noise that goes on for hours** out of his sight keeps him behind that door as blows at the house do, though it may be somebody
else's wall. `noise.note` keeps how long each one lasts and from which side it comes. After half an hour, by day, it is asked whether
he finds out (`Pounding`): blade in hand to his own windows and outer doors on that side (`noise.look_out`), and straight back. With
nobody within 15 m it is not at the house, and for six hours, or until it pauses, that one is not counted any more. Blows here, from
another side, or of another sound are.

**Nobody leaves home from a state that may not.** It hands over (`machine.hand_over`) to `Outing`, the state that goes out
for what another one wanted, and when that is done the list is looked at from the top. Only the states that name it in
`then` can. The table is made from the code (`days.table()`), a test keeps it so:

| State | May | Hands over to |
|---|---|---|
| Homeless | anything |  |
| Burning | handle things, the house, a few steps |  |
| BadAir | handle things, the house, a few steps |  |
| Hiding | handle things, the house |  |
| Breath | handle things, the house |  |
| Outing | anything |  |
| Untenable | anything |  |
| Threshold | handle things, the house |  |
| Provisions | handle things, the house |  |
| Recovering | handle things, make or read, sleep, the house | Outing |
| Hammered | anything |  |
| Pounding | handle things, the house |  |
| Listening | handle things, make or read, sleep, the house | Outing |
| Parched | only look | Outing |
| Undressed | handle things, the house, a few steps |  |
| Leftovers | handle things, the house, a few steps |  |
| Overloaded | handle things, the house, a few steps |  |
| Homeward | handle things, make or read, the house, a few steps, toward home |  |
| Laden | handle things, the house and yard |  |
| Hurt | handle things, make or read, sleep, the house and yard | Outing |
| Hungry | handle things, make or read, the house and yard | Outing |
| progress | only look |  |
| health | handle things, make or read, sleep, the house and yard | Outing |
| dead weight | handle things, the house |  |
| the kit | handle things, the house |  |
| clothes for the weather | handle things, the house |  |
| fire watch | only look |  |
| outfit | handle things, make or read, the house and yard |  |
| care | handle things, make or read, the house and yard |  |
| gear | handle things, make or read, the house and yard |  |
| lamp | handle things, make or read, the house and yard |  |
| report | only look |  |
| people | handle things, the house |  |
| water | handle things, the house | Outing |
| the hole in the wall | handle things, make or read, the house and yard |  |
| cooking | handle things, make or read, the house and yard |  |
| the dead about the house | handle things, make or read, shoot, the house and yard |  |
| StayIn | handle things, make or read, sleep, the house and yard | Outing |
| Errand | anything |  |
| Siege | anything |  |
| Unready | handle things, make or read, sleep, the house and yard | Outing |
| Trip | anything |  |
| NightEyes | handle things |  |
| Needs | handle things, make or read, the house and yard | Outing |
| Tired | handle things, sleep, the house | Outing |
| Train | handle things, make or read, the house and yard |  |
| InDen | handle things, the house |  |
| Wait | handle things, the house |  |

**Danger is no state**, it does not wait for the work to end, and while it lasts no state's list counts. Every command to the game goes through the guard
(`guard.py`): is an enemy close, he fights until nobody is back, gets his breath, goes back to where he was and carries
on. Only if he cannot (hurt, driven too far off, no end of them) the work is cut short by `Interrupted`, and the loop
decides from the top.

**An encounter is decided once** (`combat.py`): fight, leave, or take no notice. The moves of the fight (`fight.py`,
`moves.py`) then carry that out. It is asked again when others turn up or it gets worse.

**What was put down, taken off or left behind is written down at once** (`loose.py`) and struck off when it is settled,
so nothing is forgotten however the work ended.

**What he carries is decided in one place** (`inventory.py`), by three questions:

- *What does he keep on him?* The kit (`KIT` in `tables.py`: each thing with its reason and how many), what he wears and
  wields, the guns with rounds in them and what feeds them. At home everything else is put away (`stash`), and before a
  trip what is missing is fetched (`pack`). The pocket gun goes into a holster and the blade into a sheath (`quick_draw`).
- *What does he take?* What is wanted or valuable, by worth for its weight. All fits: taken, no question. It does not:
  the poorer thing makes room for the better one; when something valuable is at stake and it is not clear which is
  better, the model is asked. One thing too many is no reason to go home: only a nearly full load is, or something
  precious that had to stay. Then the bag comes back for the rest.
- *What goes when it is too much?* The loot worth least for its weight, never the kit (`unburden`). Is only kit left and
  it is still too heavy, somebody is asked. A heavy piece of the kit has to give its reason once a week.

## Who decides

`mind.py`, three levels:

1. **The rule.** One way only, or a clear case: no question asked.
2. **The decision model.** More than one way: it gets the situation, the options and what the rule would do.
3. **Whoever watches** (`cdda-agent watch`, `cdda-agent answer CHOICE`). When the model does not answer or is less than
   35% sure; when a grave choice of the model differs from the careful rule; when he leaves the house; and always for
   what no rule or model may settle: a fight in doubt, a bite without antiseptic, health going down, no progress.

With `campaign HOURS alone` nobody is asked: the model's choice stands, the rule's where the model is silent, and being
stuck ends the run.

## Another character, another world

The pilot plays anybody. What depends on who it is, is a setting of that character, and `cdda-agent character` lists them all with what
they mean: what the life is for, when to go out, what to do about strangers, what never to eat or wield, what else to pack, what to learn first,
how good a shot has to be, and so on.

```
cdda-agent character never_eat "\bmeat|bacon|fish"
cdda-agent character learn_first "archery, tailoring"
cdda-agent character hours dusk
cdda-agent character hours default
```

They stand in `characters/NAME@WORLD.toml` in the state directory, to be edited by hand too; a running autopilot takes a change up with its next
skill or answer. They are no part of a kept save: what was learned from a death still holds after `rewind`. A wrong name or value is refused.

Whoever plays somebody else in the same state directory starts with empty notes: home, dangers and people of the one before are put aside in
`characters/NAME@WORLD/` and come back with them. This needs a game that answers `who`; with an older one there is one character, `unnamed`.

Nobody needs a home set by hand: while there is none, `campaign` is in the state `Homeless` (`auto settle` does it alone). A house near by is
chosen, its rooms are walked through, and from what was seen come the bed (a room with one door, best without a window), the store (beside what
holds a fire) and the doors to the outside. A house that stands open or has no such room is noted as unfit, and the next one is tried. A home that is broken open for good is left the same way
(`auto move`, offered while a hole stays unclosed); the old one is kept in mind for up to three trips back for what was left there. `auto base`,
`auto den` and `auto door @X,Y` still set each of them by hand.

Each setting is a constant of the part that it belongs to, where its usual value stands. To make another constant a setting, add a line to `SETTINGS` in `character.py`.

## How to add something

| To add | Do this |
|---|---|
| a small thing to see to now and then | a `Chore("name", lambda me, now: ..., every=HOURS)` in `days.py` |
| something he can be in the middle of | a `State` with `may`, `wanted` and `act`, and its place in the list in `days.py` |
| a move in a fight | a function in `moves.py` that yields its name, what it means, and how it is done |
| something that differs from one character to the next | a constant of the part, and a line in `SETTINGS` in `character.py` |
| something bound to an hour of the day | `sky.at(s, HOUR)` or `sky.between(s, FROM, TO)` with the hour as it is late in July; they move it with the season |
| a command | `@skill("name ARGS")` above a method; the docstring is its help |
| a kind of trip | an entry in `OFFERS` in `errands.py`: its name, what there is to fetch, how many to offer at most, by night or not; which one is taken is asked there |
| a question | `self.mind.judge(kind, situation, question, {option: what it means}, rule)` |
| a subject of its own | a class of `Part` in a file of its own, named in `pilot.py` and `part.py` |
| a thing worth taking, a food, a danger | a line in `tables.py` |

No part has to look out for enemies or ask who is watching: the guard and the mind do that for all of them.

## The files

| | |
|---|---|
| how it runs | `pilot` puts the parts together, `part` is what they have in common, `skills` the commands, `game` one command in and one answer out, `machine` the loop, `days` the states, `guard` danger on the way, `mind` who decides, `notes` what is remembered, `loose` unfinished business, `work` long actions, `tables` what things are |
| danger | `refuge` where the badly hurt stay and recover, `foes` who is about and how strong, `combat` the encounter, `fight` one fight turn by turn, `moves` what can be done in a turn, `guns` firearms, sprays and stun guns |
| himself | `inventory` what he carries, takes and drops, `body` wounds, breath, pain and sleep, `care` clean, fed, rested and in good spirits, `gear` worn, wielded and carried, `learning` skills, `people` other survivors |
| the house | `lodging` finds the first one, `house` doors and walls, `kitchen`, `fire`, `water`, `crafts` making, building and taking apart |
| outside | `errands` which trip and how it went, `walking`, `places` the map, `looting`, `hunting`, `wilds` wild food, `sky` time, light and weather |

## Why did that happen?

Everything is written down as it goes: each command, which part asked for it, what the game answered, each decision and what was
noted. `cdda-agent why` shows the last of it, `cdda-agent why 2h` the last two hours of game time, `cdda-agent why 1h PATTERN` only
what fits. After a death the whole last stretch lies in `death-DATE-TIME.txt` in the state folder: read that before replaying anything.

## A video of it

`cdda-agent film DIR` records from now on (also after a restart) until `cdda-agent film off`; use a new folder for each recording. The
game saves a picture every 20 s of its time, 2 s with enemies in view, 5 min asleep, some 3 GB a day. Next to them go the states
entered, every choice with who made it, and the notes given with `cdda-agent answer CHOICE NOTE`: write those for whoever watches the
video. `cdda-agent film say TEXT` tells what is being done by hand. Then

    uv run --no-project --with pillow python tools/agent/film.py DIR OUT.mp4 --day "Jul 28" --home X,Y

makes the video, without what was undone by going back to an older save. `--watcher NAME` is who gave the answers.

## Tests

From `tools/agent`: `python -m unittest` (a pretend game in `tests/fake.py`, about a second). A change to how he fights or
travels is also worth a day on a copied save.

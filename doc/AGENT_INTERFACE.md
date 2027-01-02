# Agent interface

This fork lets a program (an AI agent, a script, a test) play the game through a
unix socket, while the game runs hidden. Nothing changes for a person at the
keyboard: without `--agent-socket` the code is inactive.

## Quick start

```sh
cmake -B build-agent -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo -DTILES=ON -DSOUND=OFF
ninja -C build-agent cataclysm-tiles

tools/agent/cdda-agent start        # hidden: no window, no sound
tools/agent/cdda-agent start -- --world "Oakland Acres"   # straight into a saved game
tools/agent/cdda-agent screen       # what the current screen says
tools/agent/cdda-agent state        # on the main map: status, creatures, map
tools/agent/cdda-agent goto 5 -3    # walk there
tools/agent/cdda-agent shot /tmp/a.png
tools/agent/cdda-agent stop         # kills the process, does NOT save
```

Saves, settings and the log are in `~/.local/share/cdda-agent` (or
`$CDDA_AGENT_DIR`). To save, use `save`. The newest
`cataclysm-tiles` in the source folder or in `BUILD/src` is used, or the one given
with `--bin PATH`.

To start in half the time, set `SKIP_VERIFICATION` to `true` in
`user/config/options.json` there: the game then does not check all its data
again at every start. Leave it off after changing data files.

For many games or long waits, `tools/agent/build-tuned` builds the game in
`build-pgo`, tuned with a recording of how agents play (clang, lld; 23
minutes on 12 threads with `--record`). It needs about a third less CPU than a plain build.

`cdda-agent -` reads commands from stdin and stops at the first one that fails
or is cut short. `--json` prints the raw replies.

## Commands

| Command | What it does |
|---|---|
| `state` | Date, hours since the start (`since_start`, in seconds), first and last light (`daylight`, in hours), health, wounds, needs, focus and where it is heading, mood and what weighs on it, skills, `reach` of a long weapon, the `vehicle` you sit in (`at_wheel`, `engine_on`, `speed`), visible creatures (people with `person`, `mood`, `wields`, `follows`), map around you, new messages |
| `look [RADIUS] [TEXT]` | Visible items, furniture, doors, stairs and vehicles with offsets, or only those with TEXT in their name. Fire, smoke and the like come first, as DANGER |
| `who` | Who is played: name, world, sex, profession and traits |
| `inv` | What you carry, bag by bag |
| `weigh` | How much each thing carried or within reach weighs and how much room it takes, and the room left in the pockets |
| `gear` | What is worn, with its encumbrance and weight, and every weapon in reach with the damage per second the game shows for it |
| `info ITEM` | The game's description of an item on you or next to you |
| `overmap [RADIUS]` | The known world map around you, with the nearest place of each kind |
| `messages [N]` | The message log |
| `screen` | All text on the screen, `>` marks the highlighted row; list menus as numbered entries |
| `actions` | Every action the current screen accepts, with its key and name |
| `act ID [COUNT]` | Do an action by its ID, for example `act RIGHT 5`, `act pickup`, `act QUIT` |
| `goto TILE [NEAR] [STEPS]` | Walk to a tile by a safe route, or to within NEAR tiles of it, at most STEPS. When only slime trails are in the way it wades through them; when acid or smoke that fades by itself is, the refusal says so and where |
| `travel DX DY\|NAME [anyway]` | Walk on the overmap, in map tiles of 24x24, or to the nearest place of that name; drive there if you are at the wheel (sitting in the car is not enough: step on its `controls` tile and `act control_vehicle`; on arrival the car still rolls). It goes around places marked as dangerous unless told `anyway` |
| `route DX DY` | The way `travel` would take, without going |
| `mark DX DY RADIUS NOTE`, `unmark DX DY` | Put a note on a map tile and mark that many tiles around it as dangerous; remove it |
| `car TILE` | What is known of the vehicle there: parts, fuel, what is broken |
| `take [TILE] all\|NAMES` | Pick up there, or from your own tile and those around it; NAMES separated by commas. `goto` it first if it is far. `take empty jug` takes only one with nothing in it, `take 2 clean water` two of the bottles it stands in |
| `haul [NAMES]` | Drag things along the ground that fit no bag, such as planks |
| `drop [@X,Y] NAMES`, `drop [@X,Y] all [but NAMES]` | On your tile or one next to you. A number in front is an amount: `drop 2 nail`. Worn things and what is in hand too |
| `eat`, `use`, `wear`, `takeoff`, `wield`, `read`, `reload`, `apart` + [@X,Y] NAME | With an item on you or in reach, or only what lies on that tile. The best fit counts: `water` is not soapy water, `pistol` not the holster with one in it |
| `recipes [TEXT]` | What can be made here and now, and what is missing for the rest. `recipes practice` lists the exercises (`practice`) and the real crafts that still teach something (`lessons`), with the skill, how far each leads, the time, and what it uses up |
| `make [N] NAME` | Craft it |
| `build TILE [NAME]` | Build it on that tile next to you, or go on with what is half built; without NAME, what is possible |
| `treat [PART]` | Look after a wound: the game's list of what can be done for it |
| `save` | Save the game now |
| `pick N\|TEXT` | Choose an entry of the open list menu, by number or by part of its name; in a talk, the answer. `state` then has `talk`: who it is, what they wear and think of you, what they said, and the answers with their chances. `act chat` starts one. In a trade `key LETTER RIGHT` marks an item, `key TAB` changes sides and `act CONFIRM` offers the deal |
| `find TEXT` | Move down a list, in screens that are not list menus, until TEXT is highlighted |
| `key KEY...` | Press keys: `a`, `A`, `ENTER`, `ESC`, `TAB`, `UP`, `F1`, `CTRL+A` |
| `type TEXT` | Type text into a text field |
| `shot PATH` | Save a screenshot as PNG, or as JPG if PATH ends so |
| `film DIR`, `film off` | From now on save a picture to DIR every 20 s of game time (2 s with enemies in view, 5 min asleep), also in the middle of long activities, and a line with the state to `DIR/frames.jsonl`. Use `cdda-agent film` to make a video of it |
| `clone SEED DIR` | Start a second game that goes on from this very moment, with its saves and socket in DIR. Use `cdda-agent clone DIR [SEED]` for it, see below |
| `squeeze` | Give all memory of the game to the swap, in the background. What is used comes back by itself. `start` sets `CDDA_SQUEEZE=1`, which does it once as soon as a game is loaded; `CDDA_SQUEEZE=0` keeps everything in memory |

A TILE is `DX DY`, an offset from the character (`+x` is east, `+y` is south), or
`@X,Y`, a fixed place on the map as in `pos`. Only `@X,Y` stays right after a walk.

A command is answered when the game waits for input again, with the new state.
Commands with several steps stop early, and say why, when a new hostile comes
into view, when you get hurt, when two steps in a row do not move you, or when
another screen opens. One step without moving is fine: that is how doors open.

Good to know when playing:

- Popups and questions take actions too: `act YES`, `act NO`. Beware of `act
  IGNORE`: it silences that kind of warning until the activity ends, so a sleeper
  no longer wakes up for attacks.
- Next to a corpse, `look` also shows what the dead carried. Worth a glance: some
  have a gun.
- `goto` and `travel` keep out of lit ground at night where another way exists:
  most of the dead see 40 tiles by day but 3 in the dark. `state` says when you
  stand in the light. A flashlight left on behind a window has the same effect.
- Crafting and building use what lies up to 6 tiles away.
- `eat` refuses what the stomach has no room for, since it may all come up again.
- A loose liquid: `act examine` and its direction, `pick Pour into a container`,
  then `act CONFIRM`.
  When the game asks for a direction, answer with `act LEFT`, `act UP` and so on.
- `goto` to a place out of sight walks to the nearest tile you can see and says
  so. Look again and go on from there.
- The game's safe mode asks before every step while a hostile is in view, however
  far away. Commands stop for new hostiles anyway, so `act safemode` can turn it
  off.
- Walks stop when a new hostile comes in sight, and when a known one has come
  much nearer.
- To fight, walk into the enemy. Never in the open against several: they hold
  and crush, breath runs out, and without breath the weapon drops.

## Going back: `cdda-agent keep DIR` and `cdda-agent rewind DIR`

A save alone is half of it: the autopilot also remembers places, dangers and what it tried.
`keep` saves the game and copies both into DIR, and `rewind` puts both back and starts the
game again, so nothing seen or marked in the undone run is left. What is undone is kept as
`undone-DATE` in the state directory. The autopilot keeps one before each trip:
`cdda-agent rewind before-trip-1`. The logs and the flight recorder are not rewound, as
`cdda-agent why` reads there what went wrong.

## Many games at once: `cdda-agent clone DIR [SEED]`

To try the same situation many times, load it once and clone it. A clone is a game of
its own that goes on from this very moment, with a copy of the saves in DIR:

```sh
cdda-agent clone /tmp/try1 1
cdda-agent clone /tmp/try2 2
CDDA_AGENT_DIR=/tmp/try1 cdda-agent auto fight
CDDA_AGENT_DIR=/tmp/try1 cdda-agent stop
```

It loads nothing, and the rules, which are most of the memory, exist once for all clones.
A clone with a SEED has its own luck. Without one it starts with the luck of the game it
came from: the same commands lead to the same result. The first game is not changed, so
it can wait in the situation as a template. Nothing deletes DIR.

## Many turns at once: `cdda-agent auto SKILL`

The autopilot in `tools/agent/pilot/` plays longer stretches by itself and reports in a
few lines. You set the goals, it does the steps, and hands over what it should not
decide. Its README says how it decides and where to add something. `cdda-agent auto`
with a skill it does not know lists them all; these are the most used:

| Skill | What it does |
|---|---|
| `loot NAME\|DX DY` | Go to a place, search it, pulp the corpses, bring everything home |
| `places`, `trip [TIMES]` | Which known places are worth going to, and how risky; pick one, save, loot it, come home |
| `go NAME\|DX DY\|@X,Y`, `home` | Travel, dealing with what comes up |
| `search [RADIUS] [TEXT]`, `seen TEXT` | Take what is worth having; where something was noticed |
| `fight [RADIUS]`, `pulp [RADIUS]` | Until nothing hostile is near, then search the fallen; make corpses stay dead. With a loaded gun at hand, drawing it and the shots the aiming window offers (time, chance to hit, rounds left) are among the moves |
| `treasures` | Guns, rounds, armour and the like that were seen and not taken, and the way to them. A search takes these first, and a trip that leaves one behind says so |
| `hunt DX DY`, `post` | Draw enemies from that side to a doorway and fight them there, one at a time; make this tile that doorway |
| `campaign HOURS` | Trips by night and healing by day, for that long |
| `water`, `fill` | By night with all empty bottles to the nearest known water, and back; fill them where he stands |
| `forage [DX DY]` | Pick what grows there: bushes, fruit trees, cattails, chicory and sunflowers in gardens |
| `judge DX DY avoid\|risky\|fine [NOTE]` | Your own word on a place, which then counts for every trip |
| `door @X,Y`, `lock_up` | Remember a door to the outside; clear and shut all of them (done whenever he goes to the den) |
| `move` | Look for another home when this one cannot be closed any more; what was left behind is fetched on later trips |
| `apart NAME` | Take one apart with the lamp on: a bedsheet gives 11 bandages |
| `treat`, `bandages`, `recover NAME` | Stop bleeding, clean bites with antiseptic and other wounds with soapy water, bandage, or press a hand on it without one; make bandages; fetch a lost weapon |
| `base`, `den` | Make this tile the store, or the place to rest and sleep |
| `stash`, `needs` | Drop the loot at the store; eat, drink and take painkillers, from there too |
| `pack`, `unburden` | Fetch what belongs on every trip; when overloaded, put down what is worth least for its weight |
| `cook` | light the oven beside the store, cook what is raw there, and boil water on the rest of the fire |
| `butcher` | cut up the small game that lies at the store |
| `kitchen` | both, but only when it pays; every trip starts with it |
| `siege` | call the dead of the neighbourhood to the locked door by day and thin them out from inside |
| `rest [MINUTES]`, `sleep`, `wait MINUTES` | Behind shut doors, getting up for whatever attacks |
| `read NAME` | Read a book, chapter after chapter: for a skill, or for the mood |
| `secure`, `board [RADIUS]` | Shut the doors; nail planks, from within reach, over the windows |
| `push @X,Y @X,Y` | Drag furniture from one tile to another, to block a gap with a rack |
| `smash @X,Y` | Break furniture for planks and nails |
| `make [N] NAME`, `build @X,Y NAME`, `haul @X,Y @X,Y NAMES` | As above, taken up again after each fight |

Who decides depends on how hard it is to judge:

1. **Code** does what has one right answer: walking, doors, lamps, eating, bandages, cooking, sorting, remembering.
2. **A small decision model** judges from the facts that the code lays out for it: each move in a fight, whether a way is
   too dangerous, which water to walk to, what to do with the night (loot, fetch food, forage, stay), whether to turn back.
   A way that turned the survivor back three times is given up.
   No fixed rule says what is safe; the facts name who died where, how long ago and how strong the enemies there were.
3. **You** get what is left: the model is unsure, or much is at stake (the circuit breaker, below).

In a fight every move is a choice between
those that are possible right now (strike, wait, approach, walk away, run, go
home, take up a weapon, tear gas for those that breathe, or
`carry_on`: take no further notice of something far off), made by a small decision model through OpenRouter if
`OPENROUTER_API_KEY` is set, and by a plain rule if not or if it does not answer.
Only free models are used, a second one when the first is busy, unless `CDDA_DECIDER_PAID=1`. The model says how
sure it is; below 35% the rule stands. `decisions.jsonl` in the state directory has every choice, what
the rule would have done, and why the model gave no answer, if so.

`start` sets `CDDA_QUIET=20`: while the survivor waits, sleeps or works with no enemy within 12 tiles, gas, fire,
slow items, vehicles and body temperature are worked out every 20 turns for 20 turns at once. A day of waiting takes about
half a minute instead of two. A monster further off may be noticed, and new gas or a timed item picked up, up to 20 seconds
late. `CDDA_QUIET=1` gives the normal game, which is also what a game without the agent interface always gets.

`campaign` has a circuit breaker. When rule and model disagree and the model is unsure while much is at stake, when a
fight goes badly or does not end, when there is no way out, no place worth a trip, a day without more food, a bite with
nothing to clean it, a walk held up for the eighth time, thirst or hunger that will kill and nothing at home against it, a question from the game or a plain
mistake in the code, it stops and waits. `cdda-agent watch`
sleeps until then and shows what happened, the choices and the map. Now one can play by hand, with single commands or
other skills, and then `cdda-agent answer CHOICE [xTIMES] [NOTE]` lets it go on; `answer stop` ends it. The answers are
kept in `breaker.jsonl`, to make better rules from. `campaign HOURS alone` asks nobody.

A skill turns back when the survivor is badly hurt, in strong pain, unarmed or
bleeding, or when the enemies ahead are more than 1.2 times as strong. Before a
fight it takes up the weapon with the strongest blows against that enemy, and out
of breath a light one: a blade does nothing to armour. By night it
counts on more of them than it sees, and after one trip it goes out again the
same night only if he is whole. With no water left and the throat parched he takes
any known way to it, by day as well. An enemy that comes no closer for 20 turns is left alone. He gets up for hunger and thirst about every
hour, and his lamp is put out before he sleeps.

What helped, in the order to do it: a house with a windowless room next to the
kitchen; smash its furniture and board every window on the first day (minutes of
play, planks and nails come from the furniture); trips to quiet places by
the overmap; back home before health or breath is low. Sleep by day and travel at night. Wear
little that hinders: breath and encumbrance decide most fights. Keep fires 6 tiles from
anything made of wood. Try a new dish with one portion. Copy the save folder before
every trip that could go wrong.

Fire: a light is only struck from beside the hearth, and flames seen in the base
outside it are put out with the extinguisher (or handed over, see above).

### Care and learning

The campaign looks after the survivor before anything goes wrong: every six hours at home by day it washes
filthy clothes (`wash`, with a washing kit, soap and water to spare) and has a treat when the mood is low (`care`).
In a quiet hour at home by day with a focus of 50 or more it learns something (`train`): the decision model picks
among the exercises, the crafts and the books at hand that still teach something. Below that, with a low mood, it
reads a novel instead. Focus is the share of what could be learned that is, heads for 100 + mood - pain
(with a cap when tired), and is used up by learning, so many short sessions beat one long one. Filthy clothes alone
cost more than 30 points of mood.

### Companions

Someone who has joined is asked along or left on guard before each trip, as the decision model sees fit (`company`).
On a walk the autopilot swaps places with a companion who blocks a doorway, which would otherwise cancel every step
of the walk, and waits up to two minutes at the end for those who fell behind. Back from danger it bandages their worst
wounds from the survivor's own supply (`nurse`), one bandage per body part and never the last two. The stores are
judged by the number of mouths. `state` shows a companion's mood: `Following` comes along, `Ignoring` is on guard.
A hungry companion takes food within six tiles in sight by themselves (`npc::find_nearby_food`).

## What it shows, and what not

The reports hold what a player could see at that moment: tiles, creatures and
items in sight or remembered, health as bars and not as numbers, the known part
of the world map. Nothing hidden is reported, and no command does anything that
the keyboard could not.

They are also kept short. Only new messages are sent, a window that did not
change is reduced to its name, only hurt body parts and lowered stats are listed,
and distant creatures of one kind share a line. `state` and `screen` show the
same things in full for the current screen.

## Protocol

One command per line, one JSON object per line back. `ok` is false with an
`error` if the command could not be done; `stopped` says why it ended early.
One client at a time.

`category` names what has the input. `DEFAULTMODE` is the main map; `DIRECTION`
is an open question such as "Light where?". Commands that walk or work are
refused there, because their first step would answer it.

## How it works

- `src/agent_interface.cpp` holds the socket, the commands and the reports.
- `input_manager::get_input_event()` (`src/sdltiles.cpp`) waits for commands
  instead of window events. Everything is on the main thread, so a command always
  runs at a point where the game waits for the player.
- `input_context::handle_input()` returns an action asked for by ID, so key
  bindings do not matter. Keys and text are sent as real SDL events.
- Text on the screen is recorded as it is drawn: curses windows in
  `curses_drawwindow()`, ImGui windows through two hooks in `imgui_draw.cpp`.
- Errors in the game that would wait for a key are written to `debug.log` and
  reported as a message instead.
- The game is hidden by SDL's `offscreen` video driver and drawn by its software
  renderer, so screenshots still work.

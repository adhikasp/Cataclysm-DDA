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
`$CDDA_AGENT_DIR`). To save, use `act quicksave`. The newest
`cataclysm-tiles` in the source folder or in `BUILD/src` is used, or the one given
with `--bin PATH`.

`cdda-agent -` reads commands from stdin and stops at the first one that fails
or is cut short. `--json` prints the raw replies.

## Commands

| Command | What it does |
|---|---|
| `state` | Date, health, wounds, needs, visible creatures, map around you, new messages |
| `look [RADIUS] [TEXT]` | Visible items, furniture, doors, stairs and vehicles with offsets, or only those with TEXT in their name. Fire, smoke and the like come first, as DANGER |
| `inv` | What you carry, bag by bag |
| `info ITEM` | The game's description of an item on you or next to you |
| `overmap [RADIUS]` | The known world map around you, with the nearest place of each kind |
| `messages [N]` | The message log |
| `screen` | All text on the screen, `>` marks the highlighted row; list menus as numbered entries |
| `actions` | Every action the current screen accepts, with its key and name |
| `act ID [COUNT]` | Do an action by its ID, for example `act RIGHT 5`, `act pickup`, `act QUIT` |
| `goto TILE [NEAR] [STEPS]` | Walk to a tile by a safe route, or to within NEAR tiles of it, at most STEPS |
| `travel DX DY\|NAME` | Walk on the overmap, in map tiles of 24x24, or to the nearest place of that name |
| `take TILE all\|NAMES` | Pick up there, NAMES separated by commas; `goto` it first if it is far |
| `haul [NAMES]` | Drag things along the ground that fit no bag, such as planks |
| `drop [@X,Y] NAMES`, `drop [@X,Y] all [but NAMES]` | On your tile or one next to you. A number in front is an amount: `drop 2 nail` |
| `eat`, `use`, `wear`, `takeoff`, `wield`, `read` + NAME | With an item on you or in reach |
| `recipes [TEXT]` | What can be made here and now, and what is missing for the rest |
| `make [N] NAME` | Craft it |
| `build TILE [NAME]` | Build it on that tile next to you, or go on with what is half built; without NAME, what is possible |
| `treat [PART]` | Look after a wound: the game's list of what can be done for it |
| `save` | Save the game now |
| `pick N\|TEXT` | Choose an entry of the open list menu, by number or by part of its name |
| `find TEXT` | Move down a list, in screens that are not list menus, until TEXT is highlighted |
| `key KEY...` | Press keys: `a`, `A`, `ENTER`, `ESC`, `TAB`, `UP`, `F1`, `CTRL+A` |
| `type TEXT` | Type text into a text field |
| `shot PATH` | Save a screenshot as PNG |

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
- Crafting and building use what lies up to 6 tiles away.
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

## Many turns at once: `cdda-agent auto SKILL`

`tools/agent/autopilot.py` plays longer stretches by itself and reports in a few
lines. You set the goals, it does the steps:

| Skill | What it does |
|---|---|
| `loot NAME\|DX DY` | Go to a place, search it, pulp the corpses, bring everything home |
| `places`, `trip [TIMES]` | Which known places are worth going to, and how risky; pick one, save, loot it, come home |
| `go NAME\|DX DY\|@X,Y`, `home` | Travel, dealing with what comes up |
| `search [RADIUS] [TEXT]`, `seen TEXT` | Take what is worth having; where something was noticed |
| `fight [RADIUS]`, `pulp [RADIUS]` | Until nothing hostile is near; make corpses stay dead |
| `hunt DX DY`, `post` | Draw enemies from that side to a doorway and fight them there, one at a time; make this tile that doorway |
| `treat`, `bandages`, `recover NAME` | Stop bleeding and bandage; make bandages; fetch a lost weapon |
| `base`, `den` | Make this tile the store, or the place to rest and sleep |
| `stash`, `needs` | Drop the loot at the store; eat, drink and take painkillers, from there too |
| `rest [MINUTES]`, `sleep` | Behind shut doors, getting up for whatever attacks |
| `secure`, `board [RADIUS]` | Shut the doors; nail planks, from within reach, over the windows |
| `smash @X,Y` | Break furniture for planks and nails |
| `make [N] NAME`, `build @X,Y NAME`, `haul @X,Y @X,Y NAMES` | As above, taken up again after each fight |

Code does the walking and the chores. In a fight every move is a choice between
those that are possible right now (strike, wait, approach, walk away, run, go
home, take up a weapon), made by a small decision model through OpenRouter if
`OPENROUTER_API_KEY` is set, and by a plain rule if not or if it does not answer.
Only a free model is used unless `CDDA_DECIDER_PAID=1`; `CDDA_DECIDER_MAX` caps
the calls per day. `decisions.jsonl` in the state directory has every choice, what
the rule would have done, and why the model gave no answer, if so.

A skill turns back when the survivor is badly hurt, in strong pain, unarmed or
bleeding, or when the enemies ahead are more than 2.5 times as strong. It cannot
treat bleeding.

What helped, in the order to do it: a house with a windowless room next to the
kitchen; smash its furniture and board every window on the first day (minutes of
play, planks and nails come from the furniture); trips to quiet places by
the overmap; back home before health or breath is low. Keep fires 6 tiles from
anything made of wood. Try a new dish with one portion. Copy the save folder before
every trip that could go wrong.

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

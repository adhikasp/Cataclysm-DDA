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
| `state` | Date, health, needs, visible creatures, map around you, new messages |
| `look [RADIUS]` | Visible items, furniture, doors, stairs and vehicles with offsets |
| `overmap [RADIUS]` | The known world map around you, with the nearest place of each kind |
| `messages [N]` | The message log |
| `screen` | All text on the screen, `>` marks the highlighted row; list menus as numbered entries |
| `actions` | Every action the current screen accepts, with its key and name |
| `act ID [COUNT]` | Do an action by its ID, for example `act RIGHT 5`, `act pickup`, `act QUIT` |
| `goto DX DY [NEAR]` | Walk to an offset from you by a safe route, or to within NEAR tiles of it |
| `pick N\|TEXT` | Choose an entry of the open list menu, by number or by part of its name |
| `find TEXT` | Move down a list, in screens that are not list menus, until TEXT is highlighted |
| `key KEY...` | Press keys: `a`, `A`, `ENTER`, `ESC`, `TAB`, `UP`, `F1`, `CTRL+A` |
| `type TEXT` | Type text into a text field |
| `shot PATH` | Save a screenshot as PNG |

Offsets are relative to the character: `+x` is east, `+y` is south.

A command is answered when the game waits for input again, with the new state.
Commands with several steps stop early, and say why, when a new hostile comes
into view, when you get hurt, when two steps in a row do not move you, or when
another screen opens. One step without moving is fine: that is how doors open.

Good to know when playing:

- Popups and questions take actions too: `act YES`, `act NO`, `act IGNORE`.
  When the game asks for a direction, answer with `act LEFT`, `act UP` and so on.
- `goto` to a place out of sight walks to the nearest tile you can see and says
  so. Look again and go on from there.
- The game's safe mode asks before every step while a hostile is in view, however
  far away. Commands stop for new hostiles anyway, so `act safemode` can turn it
  off.
- To fight, walk into the enemy.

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
- The game is hidden by SDL's `offscreen` video driver and drawn by its software
  renderer, so screenshots still work.

"""The way back: a save kept together with what the autopilot knew then, so an undone run leaves no mark on either."""
import shutil
import time

NOTES = "agent-notes"  # the folder inside a kept save


def notes_of(state):
    """What the autopilot remembers; its logs go on through a rewind, as it is there that one reads what went wrong."""
    return [f for f in state.iterdir() if f.is_file() and (f.suffix == ".json" or f.name == "last_dose")
            and f.name != "shown.json" and not f.name.startswith("breaker")]


def keep(state, target):
    """The saves and the notes as they are on disk, in target."""
    shutil.copytree(state / "user" / "save", target)
    (target / NOTES).mkdir()
    for f in notes_of(state):
        shutil.copy2(f, target / NOTES)


def rewind(state, source):
    """Put them back; what is there now is kept too, and where is returned. The game must not run."""
    if not (source / NOTES).is_dir():
        raise ValueError(f"{source} is no save kept with its notes")
    undone = state / f"undone-{time.strftime('%Y%m%d-%H%M%S')}"
    keep(state, undone)
    shutil.rmtree(state / "user" / "save")
    shutil.copytree(source, state / "user" / "save", ignore=shutil.ignore_patterns(NOTES))
    for f in notes_of(state):
        f.unlink()
    for f in (source / NOTES).iterdir():
        shutil.copy2(f, state)
    return undone

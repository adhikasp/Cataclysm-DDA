"""Who is played, and what is particular about them: each one has settings of their own, and notes of their own.

The pilot plays anybody. What depends on who it is stands in SETTINGS: every one of them is a constant of the part that it
belongs to, where its usual value stands too, and a character's file (`characters/NAME@WORLD.toml` beside the notes) replaces
it for that one only. The file is no part of a kept save: what was learned from a death still holds after the way back.
The notes (home, dangers, people, what lies where) are put aside when somebody else is played, and come back with them.
"""
import importlib
import json
import re
import tomllib
from typing import Any, NamedTuple

from kept import notes_of
from .part import Part, Stop

NOBODY = "unnamed"  # an older game does not say who is played


class Setting(NamedTuple):
    of: str  # the part, and the constant of it with the usual value
    kind: Any  # number, yes/no, text, pattern, words, things, or the choices there are
    means: str
    low: float = 0
    high: float = 1e9


SETTINGS = {
    "goal": Setting("decider.GOAL", "text", "what this life is for; the decision model weighs everything by it"),
    "about": Setting("decider.ABOUT", "text", "what the decision model should know of this character beside the traits, such as what they never do"),
    "hours": Setting("sky.HOURS", ("auto", "day", "dusk", "night"), "when to go out; auto: by night, or at dusk while there is no lamp"),
    "strangers": Setting("people.STRANGERS", ("judge", "talk", "leave", "retreat"), "what to do when another survivor is met; judge: ask every time"),
    "fight_odds": Setting("body.TOO_MANY", "number", "enemies this many times as strong as the character are not fought when there is a way around", .1, 10),
    "sure_shot": Setting("guns.SURE", "number", "percent to hit that a single shot needs", 1, 100),
    "last_rounds": Setting("guns.LAST", "number", "with no more rounds than this, and no full magazine, the gun counts as spent", 0, 1000),
    "never_wield": Setting("gear.NEVER", "pattern", "weapons this character does not fight with"),
    "never_eat": Setting("kitchen.NEVER", "pattern", "food and drink this character does not touch, beside what the game says does not agree with them"),
    "alcohol": Setting("kitchen.DRINKS", "yes/no", "whether a glass is allowed"),
    "carry_also": Setting("inventory.ALSO", "things", 'more that is packed for every trip: [["what for", ["name", "or this"], 2]]'),
    "leave_home": Setting("inventory.NOT_PACKED", "pattern", "what of the usual kit is not packed"),
    "laden": Setting("inventory.LADEN", "number", "percent of what they can carry with which the load goes home", 10, 150),
    "worth_taking": Setting("inventory.LITTLE", "number", "what is worth less than this stays where it lies", 0, 100),
    "learn_first": Setting("learning.FIRST", "words", "skills to train before all others, as the game names them"),
    "focus_to_learn": Setting("learning.FOCUSED", "number", "with less focus than this nothing is trained", 0, 200),
    "water_in_den": Setting("refuge.LITRES", "number", "litres; with less, whoever recovers in the den has to go out for more", 0, 100),
    "meals_in_den": Setting("refuge.MEALS", "number", "the same for portions of food", 0, 100),
    "picking_range": Setting("wilds.LEASH", "number", "map tiles that berry picking and wood cutting may lead away from where they began", 1, 50),
    "unsure": Setting("decider.UNSURE", "number", "how sure, from 0 to 1, the decision model has to be, or the rule decides", 0, 1),
}


def usual(key):
    """The value that the part itself has for it."""
    part, name = SETTINGS[key].of.split(".")
    module = importlib.import_module("decide" if part == "decider" else f".{part}", None if part == "decider" else __package__)
    return getattr(getattr(module, part.capitalize()), name)


def checked(key, value):
    """@return the value as the part wants it. Raises Stop when there is no such setting, or this cannot be its value."""
    if key not in SETTINGS:
        raise Stop(f"there is no setting {key}. There are: {', '.join(SETTINGS)}")
    _of, kind, _means, low, high = SETTINGS[key]
    texts = lambda v: isinstance(v, list) and all(isinstance(x, str) and x for x in v)
    if isinstance(kind, tuple):
        good, wants = value in kind, "one of " + ", ".join(kind)
    elif kind == "number":
        good = isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high
        wants = f"a number from {low:g} to {high:g}"
    elif kind == "yes/no":
        good, wants = isinstance(value, bool), "yes or no"
    elif kind == "words":
        good, wants = texts(value), "a list of words"
    elif kind == "things":
        good = isinstance(value, list) and all(isinstance(t, list) and len(t) == 3 and isinstance(t[0], str) and texts(t[1]) and t[1] and
                                               type(t[2]) is int and t[2] > 0 for t in value)
        wants = 'a list like [["to cut with", ["bread knife", "pocket knife"], 1]]'
    else:
        good, wants = isinstance(value, str), "text"
        if good and kind == "pattern":
            try:
                re.compile(value)
            except re.error as why:
                good, wants = False, f"a pattern ({why})"
    if not good:
        raise Stop(f"{key} has to be {wants}, not {value!r}")
    return value


def from_words(key, text):
    """The value of a setting as it is typed on the command line."""
    kind = SETTINGS[key].kind if key in SETTINGS else None
    try:
        if kind == "number" or kind == "things":
            return checked(key, json.loads(text))
    except ValueError:
        return checked(key, text)  # which says what it should be
    if kind == "yes/no":
        return checked(key, {"yes": True, "no": False}.get(text.lower(), text))
    return checked(key, [w.strip() for w in text.split(",") if w.strip()] if kind == "words" else text)


def slug(who):
    return re.sub(r"[^\w@-]+", "-", f"{who['name']}@{who['world']}".lower()).strip("-") if who else NOBODY


def known(state):
    """Whose notes lie in @p state: {name, world}, or None."""
    try:
        return json.loads((state / "whose.json").read_text())
    except (OSError, ValueError):
        return None


def file_of(state, who):
    return state / "characters" / f"{slug(who)}.toml"


def read(file):
    """The settings in that file; raises Stop when something in it is wrong, as a setting passed over in silence costs a life."""
    try:
        return {key: checked(key, value) for key, value in tomllib.loads(file.read_text()).items()}
    except FileNotFoundError:
        return {}
    except (tomllib.TOMLDecodeError, Stop) as why:
        raise Stop(f"{file}: {why}") from None


def write(file, settings):
    file.parent.mkdir(exist_ok=True)
    lines = ["# What is particular about this character. `cdda-agent character` lists all that can be set."]
    for key, value in settings.items():
        lines += ["", f"# {SETTINGS[key].means}", f"{key} = {json.dumps(value, ensure_ascii=False)}"]
    new = file.with_suffix(".new")
    new.write_text("\n".join(lines) + "\n")
    new.rename(file)


def change(state, who, key, text):
    """Set one of them for that character, or with `default` leave it to the part again."""
    file = file_of(state, who)
    settings = read(file)
    if text == "default":
        checked(key, usual(key) if key in SETTINGS else None)
        settings.pop(key, None)
    else:
        settings[key] = from_words(key, text)
    write(file, settings)
    return settings


def listed(state, who, only=None):
    if only:
        checked(only, usual(only) if only in SETTINGS else None)
    settings = read(file_of(state, who))
    told = lambda v: ("yes" if v else "no") if isinstance(v, bool) else json.dumps(v, ensure_ascii=False) if isinstance(v, (str, list)) else f"{v:g}"
    lines = [f"{who['name']} in {who['world']}" if who else "whoever is played (the game did not say who)", f"settings: {file_of(state, who)}"]
    for key, s in SETTINGS.items():
        if only and key != only:
            continue
        lines.append(f"  {key} = {told(settings.get(key, usual(key)))}{'  (set)' if key in settings else ''}\n      {s.means}")
    return "\n".join(lines)


class Character(Part):
    """Who is played: their settings go to the parts, and the notes that lie ready are theirs."""

    def start(self):
        reply = self.game.send("who")
        self.who = {k: reply[k] for k in ("name", "world")} if reply.get("ok") and reply.get("name") and reply.get("world") else None
        self.traits = reply.get("traits", []) if self.who else []
        state = self.notes.state_dir
        if self.who:
            self.take_over(state)
        self.settings = {}
        self.use(read(file_of(state, self.who)))
        if self.who and self.mind.decider:
            self.mind.decider.born = self.describe(reply)

    @staticmethod
    def describe(r):
        """What the decision model is told of them: not the name, which decides nothing."""
        return (f"The survivor: {r.get('sex', '')}, {r.get('profession', '')}".rstrip(", ") +
                (f". Traits: {', '.join(r['traits'])}" if r.get("traits") else "") + ".")

    def use(self, settings):
        """These hold from now on, and for all others what is usual."""
        for key in {*self.settings, *settings}:
            part, name = SETTINGS[key].of.split(".")
            part = self.mind.decider if part == "decider" else vars(self)[part]
            if part is None:  # nobody decides
                continue
            if key in settings:
                setattr(part, name, settings[key])
            else:
                vars(part).pop(name, None)
        self.settings = settings

    def reread(self):
        """What was set from outside while a skill waited for an answer. A slip in the file must not end a fight: then all stays as it was."""
        try:
            self.use(read(file_of(self.notes.state_dir, self.who)))
        except Stop as why:
            self.game.say(f"the settings stay as they were: {why}")

    def set(self, key, text):
        self.use(change(self.notes.state_dir, self.who, key, text))

    def take_over(self, state):
        """The notes of whoever was played before are put aside, and those of this one come back. Notes that are nobody's
        yet were made before this was told apart: they are this one's."""
        before = known(state)
        if before == self.who:
            return
        if before:
            aside, mine = (state / "characters" / slug(who) for who in (before, self.who))
            aside.mkdir(parents=True, exist_ok=True)
            for f in notes_of(aside):  # older than what comes now
                f.unlink()
            for f in notes_of(state):
                f.rename(aside / f.name)
            for f in notes_of(mine) if mine.is_dir() else ():
                f.rename(state / f.name)
        elif (loose := file_of(state, None)).exists() and not file_of(state, self.who).exists():
            loose.rename(file_of(state, self.who))
        (state / "whose.json").write_text(json.dumps(self.who, ensure_ascii=False))

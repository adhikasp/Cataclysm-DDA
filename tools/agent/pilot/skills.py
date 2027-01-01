"""What the pilot can be told to do: `@skill` above a method of any part makes it a command of its own.

The usage line names the command and its arguments: `[X]` may be left out, `X...` takes all the words that remain, and
the kinds in NUMBERS become numbers. The first paragraph of the docstring is the help text.
"""
import inspect
import re
from typing import Callable, NamedTuple

from .part import Stop

NUMBERS = {"TILES": int, "MINUTES": int, "TIMES": int, "DX": int, "DY": int, "HOURS": float}


class Skill(NamedTuple):
    usage: str
    call: Callable

    @property
    def help(self):
        text = inspect.getdoc(self.call) or ""
        return " ".join(text.split("\n\n")[0].split())

    def run(self, words):
        values = arguments(self.usage, words)
        while values and values[-1] is None:  # left out: the method knows best
            values.pop()
        return self.call(*values)


def skill(usage):
    def mark(method):
        method.usage = usage
        return method
    return mark


def arguments(usage, words):
    """The words as the values that the usage line asks for. An optional number that is none is left out."""
    words, values = list(words), []
    for slot in usage.split()[1:]:
        kind, optional, rest = re.sub(r"[][.]", "", slot), slot.startswith("["), "..." in slot
        if rest:
            values.append(" ".join(words))
            words = []
            if not values[-1] and not optional:
                raise Stop(f"usage: {usage}")
        elif words:
            try:
                values.append(NUMBERS.get(kind, str)(words[0]))
                words.pop(0)
            except ValueError:
                if not optional:
                    raise Stop(f"usage: {usage}") from None
                values.append(None)
        elif optional:
            values.append(None)
        else:
            raise Stop(f"usage: {usage}")
    if words:
        raise Stop(f"usage: {usage}")
    return values


def skills_of(parts):
    """{name: Skill} of everything marked in these parts."""
    found = {}
    for part in parts:
        for name in dir(type(part)):
            method = getattr(type(part), name)
            if usage := getattr(method, "usage", None):
                word = usage.split()[0]
                if word in found:
                    raise ValueError(f"two skills are called {word}")
                found[word] = Skill(usage, getattr(part, name))
    return dict(sorted(found.items()))


def help_text(skills):
    return "\n".join(f"  {s.usage}\n      {s.help}" for s in skills.values())

"""Puts the parts together and runs the skill it is told to."""
import importlib
import time

from recorder import why as recorded

from .part import Died, Halt, Interrupted, Stop
from .skills import help_text, skills_of

# In this order they are made: notes come first, for the others begin with what was noted.
PARTS = ("character", "notes", "mind", "game", "sky", "foes", "guard", "loose", "work", "gear", "guns", "combat", "air", "body", "care", "walking", "driving", "house", "refuge", "fire", "water",
         "kitchen", "crafts", "learning", "looting", "inventory", "wilds", "places", "lodging", "noise", "people", "hunting", "errands", "machine", "days")


class Pilot:
    def __init__(self, ask, decider, state_dir):
        """@p ask sends one line to the game and returns its reply, @p decider picks where the code alone should not."""
        self.parts = {}
        for name in PARTS:
            self.parts[name] = getattr(importlib.import_module(f".{name}", __package__), name.capitalize())()
        for part in self.parts.values():
            vars(part).update(self.parts)
        self.notes, self.mind, self.game = self.parts["notes"], self.parts["mind"], self.parts["game"]
        self.notes.state_dir, self.mind.decider, self.game.send = state_dir, decider, ask
        for part in self.parts.values():
            part.start()
        self.skills = skills_of(self.parts.values())

    def __getattr__(self, name):  # pilot.combat and so on
        try:
            return self.__dict__["parts"][name]
        except KeyError:
            raise AttributeError(name) from None

    def run(self, words):
        """One skill, from its name and arguments. @return (what it has to say, the game's messages meanwhile)."""
        name, args = words[0], words[1:]
        skill, game = self.skills.get(name), self.game
        if not skill:
            return [f"there is no skill {name}. There are:", help_text(self.skills)], []
        try:
            game.tidy()
            if name != "judge":  # its note is free text
                # whoever started a skill is there to be asked: without him and without the model a rule would decide
                self.mind.breaker, self.mind.started = "alone" not in args, True
                args = [a for a in args if a != "alone"]
            game.trace.note(f"skill: {' '.join(words)}")
            skill.run(args)
        except Died as why:
            game.say(f"STOPPED: {why}")
            self.combat.obituary()
            last = self.notes.state_dir / f"death-{time.strftime('%Y%m%d-%H%M%S')}.txt"
            last.write_text(recorded(self.notes.state_dir, 300))  # the record itself rolls over in time
            game.say(f"the last of it is in {last}")
        except (Stop, Halt) as why:
            game.say(f"STOPPED: {why}")
        except Interrupted as why:
            game.say(f"STOPPED: cut short, {why}")
            self.parts["machine"].unwind()
        if self.parts["loose"].open:
            with self.parts["guard"].off_duty():  # only a look: ended in the middle of a fight, it began the next one
                self.parts["loose"].worn_again()  # the hatchet in his hand was told of as lying in the grass
        for loose_end in self.parts["loose"].open:
            x, y, _z = loose_end["at"]
            game.say(f"NOT SETTLED YET: @{x},{y} {self.parts['loose'].told(loose_end)}")
        self.notes.keep_notes()
        with open(self.notes.state_dir / "messages.log", "a") as log:
            log.write(f"--- {' '.join(words)}\n" + "\n".join(game.messages) + "\n")
        if self.combat.turns_fought:
            game.say(f"({self.combat.turns_fought} turns of fighting)")
        return game.log_lines, game.messages

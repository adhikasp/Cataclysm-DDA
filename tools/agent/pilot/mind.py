"""Who decides: the decision model where it is sure, whoever watches where it is not."""
import json
import time

from .part import Halt, Part


class Mind(Part):
    """Who decides: the decision model where it is sure, whoever watches where it is not."""

    def start(self):
        self.breaker = False  # whether someone is there to be asked, see handback()
        self.started = False  # whether a skill was started at all: without one no fight begins by itself, see Guard.settle()
        self.again = 1
        self.asked = False  # whether the last thing judged was decided by whoever watches
        self.question_file = self.notes.state_dir / "breaker.json"
        self.answer_file = self.notes.state_dir / "breaker-answer.json"

    def handback(self, kind, why, options, text="", rule=None):
        """The circuit breaker: what is too unclear for a rule goes to whoever watches (`cdda-agent watch`), who may
        also play on by hand before the answer. The game is turn-based, so waiting costs nothing.
        Gives back [choice, how often]; with nobody there it is the rule's."""
        if not self.breaker:
            return [rule, 1]
        self.notes.keep_notes()
        self.answer_file.unlink(missing_ok=True)
        question = {"kind": kind, "why": why, "text": text, "rule": rule,
                    "options": {**options, "stop": "end the autopilot here"}}
        self.game.say(f"BREAKER ({kind}): {why}")
        self.question_file.write_text(json.dumps(question, ensure_ascii=False))
        while not self.answer_file.exists():
            time.sleep(.3)
        choice, times, note = json.loads(self.answer_file.read_text())
        self.answer_file.unlink()
        self.question_file.unlink()
        with (self.notes.state_dir / "breaker.jsonl").open("a") as f:  # what better rules could be made from
            f.write(json.dumps({**question, "answer": choice, "times": times, "note": note}, ensure_ascii=False) + "\n")
        self.game.say(f"ANSWER: {choice}" + (f" x{times}" if times > 1 else "") + (f", {note}" if note else ""))
        self.game.caption(kind=kind, by="watcher", choice=choice, told=options.get(choice), note=note, asked=why)
        if choice == "stop":
            raise Halt("told to stop: " + why)
        self.notes.load_notes()  # other skills may have run meanwhile
        self.game.last = None
        return [choice, times]

    def pick(self, kind, text, ask, options, rule):
        """The model's choice, or the rule's where it is unsure."""
        choice, d = self.decider.pick(kind, text, ask, options, rule), self.decider
        self.game.trace.note(f"{kind}: {choice} of {', '.join(options)}, " +
                             (f"the model said {d.said}, {d.sure:.0%} sure" if d.said else "by the rule, the model gave no answer"))
        self.game.caption(kind=kind, by="model" if d.said and d.sure >= d.UNSURE else "rule", choice=choice, told=options.get(choice),
                          leans=d.said, sure=round(d.sure, 2))
        return choice

    def judge(self, kind, text, ask, options, rule, up=False, grave=False, keep=None):
        """What is safe or wise is no matter for a fixed rule: the model chooses from the facts, and when it is unsure
        whoever watches does. Only with neither of them there it is @p rule, which should be the careful one. With @p up it is always the
        watcher's: to leave the house is what the survivor dies of, and it comes up a few times a day at most; "either way": to stay in
        as well. With @p grave it is when
        the model would be bolder than the careful rule: it walked around a gang of twenty that had seen it, and died.
        @p keep is what whoever watches chose a moment ago: nothing but they themselves goes against that."""
        self.asked = False
        if len(options) < 2:
            return next(iter(options), rule)
        choice, d = self.pick(kind, text, ask, options, rule), self.decider
        if not self.breaker or d.said and d.sure >= d.UNSURE and not (up and (up == "either way" or choice not in ("wait", "stay"))) and \
                not (grave and choice != rule) and not (keep and choice != keep):
            return choice
        said = f"the model leans to {d.said}, {d.sure:.0%} sure" if d.said else "the model gave no answer"
        self.asked = True
        picked, self.again = self.handback(kind, f"{ask} ({said})", options, text, rule)
        return picked

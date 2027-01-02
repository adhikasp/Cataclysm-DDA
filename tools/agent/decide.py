"""Picks one of a few options with a small decision model, or with a plain rule.

The model is asked through OpenRouter's Decisions API, and only when OPENROUTER_API_KEY is
set. It must be a free one unless CDDA_DECIDER_PAID=1. It says how sure it is, and an unsure
answer counts less: the rule stands then, and the caller may ask someone wiser (see `doubt`).
Every choice is logged to decisions.jsonl in the state directory, with what the rule said, so
the two can be compared.
"""
import http.client
import json
import os
import time

class Decider:
    GAME = "Cataclysm: Dark Days Ahead, a turn-based zombie survival game."
    GOAL = "The survivor wants a safe base with plenty of food, tools and weapons, and above all to stay alive."
    ABOUT = ""  # what else there is to know of this one, see pilot/character.py
    born = ""  # what the game says of them
    UNSURE = .35  # below this it is hardly better than a guess among the options

    def __init__(self, state_dir):
        self.log = state_dir / "decisions.jsonl"
        self.models = os.environ.get("CDDA_DECIDER", "perplexity/pplx-decider-v1.3:free,"
                                     "perplexity/pplx-decider-flash-v1.3:free").split(",")
        self.busy_until = {}  # a model that is busy rests while the next one is asked
        self.key = os.environ.get("OPENROUTER_API_KEY")
        self.conn = None
        self.pause_until = 0
        self.trouble = None  # why the model last gave no answer
        self.said, self.sure = None, 0  # its last answer, and how sure it was, 0 to 1
        if not all(m.endswith(":free") for m in self.models) and os.environ.get("CDDA_DECIDER_PAID") != "1":
            self.key = None

    def ask(self, text, questions):
        """The model's answers, {question: {choice, confidence, ...}}, or None if it cannot be asked. Where all are
        busy for only a few seconds it asks once more: the game stands still meanwhile."""
        for again in (True, False):
            if not self.key or time.monotonic() < self.pause_until:
                return None
            for model in self.models:
                if self.key and time.monotonic() >= self.busy_until.get(model, 0):
                    if (answers := self._ask_model(model, text, questions)) is not None:
                        return answers
            rest = min(self.busy_until.get(m, 0) for m in self.models) - time.monotonic()
            if not again or not 0 < rest <= 6:
                return None
            time.sleep(rest)

    def _ask_model(self, model, text, questions):
        body = json.dumps({"model": model, "state": " ".join(filter(None, (self.GAME, self.GOAL, self.born, self.ABOUT))) + "\n" + text, "questions": questions})
        try:
            if self.conn is None:
                self.conn = http.client.HTTPSConnection("openrouter.ai", timeout=8)
            self.conn.request("POST", "/api/v1/decisions", body, {
                "Authorization": "Bearer " + self.key, "Content-Type": "application/json"})
            reply = self.conn.getresponse()
            data = reply.read()
        except (OSError, http.client.HTTPException) as why:
            self.conn = None
            self.trouble = repr(why)
            self.pause_until = time.monotonic() + 5
            return None
        if reply.status != 200:
            self.trouble = f"{reply.status} {data[:200].decode(errors='replace')}"
            if reply.status in (400, 401, 402, 403, 404):
                self.key = None  # asking again would not help
            else:  # busy, or no free calls left today
                self.busy_until[model] = time.monotonic() + (600 if b"per-day" in data else 5)
                self.conn = None
            return None
        self.trouble = None
        return json.loads(data)["answers"]

    def pick(self, name, text, instructions, options, rule):
        """One of the keys of @p options; @p rule is the choice without a model, or when it is unsure."""
        t0 = time.monotonic()
        answer = None
        if len(options) > 1:
            answer = self.ask(text, {name: {"type": "choice", "instructions": instructions,
                                            "criteria": options}})
        answer = (answer or {}).get(name, {})
        choice = answer.get("choice")
        if choice not in options:
            choice = None
        self.said, self.sure = choice, answer.get("confidence") or 0
        with open(self.log, "a") as f:
            f.write(json.dumps({"at": time.time(), "name": name, "text": text, "options": options,
                                "rule": rule, "model": choice, "sure": round(self.sure, 2),
                                "ms": round((time.monotonic() - t0) * 1000),
                                "trouble": self.trouble}) + "\n")
        return choice if choice and self.sure >= self.UNSURE else rule

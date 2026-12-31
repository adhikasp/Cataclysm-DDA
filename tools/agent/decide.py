"""Picks one of a few options with a small decision model, or with a plain rule.

The model is asked through OpenRouter's Decisions API, and only when OPENROUTER_API_KEY is
set. It must be a free one unless CDDA_DECIDER_PAID=1. $CDDA_DECIDER_MAX caps the calls per
UTC day (default 900), as an account gets about 1,000 free ones, shared by everything that uses it.
Every choice is logged to decisions.jsonl in the state directory, with what the rule said, so
the two can be compared.
"""
import http.client
import json
import os
import time

TASK = ("Cataclysm: Dark Days Ahead, a turn-based zombie survival game. The survivor wants a safe "
        "base with plenty of food, tools and weapons, and above all to stay alive.")


class Decider:
    def __init__(self, state_dir):
        self.log = state_dir / "decisions.jsonl"
        self.count_file = state_dir / "decider-calls.json"
        self.models = os.environ.get("CDDA_DECIDER", "perplexity/pplx-decider-v1.3:free,"
                                     "perplexity/pplx-decider-flash-v1.3:free").split(",")
        self.busy_until = {}  # a model that is busy rests while the next one is asked
        self.most = int(os.environ.get("CDDA_DECIDER_MAX", "900"))
        self.key = os.environ.get("OPENROUTER_API_KEY")
        self.conn = None
        self.pause_until = 0
        self.trouble = None  # why the model last gave no answer
        if not all(m.endswith(":free") for m in self.models) and os.environ.get("CDDA_DECIDER_PAID") != "1":
            self.key = None

    def _spend_call(self):
        today = time.strftime("%Y-%m-%d", time.gmtime())
        try:
            used = json.loads(self.count_file.read_text())
        except (OSError, ValueError):
            used = {}
        n = used.get(today, 0)
        if n >= self.most:
            return False
        self.count_file.write_text(json.dumps({today: n + 1}))
        return True

    def ask(self, text, questions):
        """The model's answers, {question: choice}, or None if it cannot be asked."""
        if not self.key or time.monotonic() < self.pause_until:
            return None
        for model in self.models:
            if self.key and time.monotonic() >= self.busy_until.get(model, 0):
                if (answers := self._ask_model(model, text, questions)) is not None:
                    return answers
        return None

    def _ask_model(self, model, text, questions):
        if not self._spend_call():
            self.trouble = f"the cap of {self.most} calls a day is reached"
            return None
        body = json.dumps({"model": model, "state": TASK + "\n" + text, "questions": questions})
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
            else:  # busy or too many calls
                self.busy_until[model] = time.monotonic() + 5
                self.conn = None
            return None
        self.trouble = None
        return {k: a["choice"] for k, a in json.loads(data)["answers"].items()}

    def pick(self, name, text, instructions, options, rule):
        """One of the keys of @p options; @p rule is the choice without a model."""
        t0 = time.monotonic()
        answer = None
        if len(options) > 1:
            answer = self.ask(text, {name: {"type": "choice", "instructions": instructions,
                                            "criteria": options}})
        choice = (answer or {}).get(name)
        if choice not in options:
            choice = None
        with open(self.log, "a") as f:
            f.write(json.dumps({"at": time.time(), "name": name, "text": text, "options": options,
                                "rule": rule, "model": choice,
                                "ms": round((time.monotonic() - t0) * 1000),
                                "trouble": self.trouble}) + "\n")
        return choice or rule

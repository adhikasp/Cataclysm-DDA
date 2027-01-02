"""The flight recorder: every command to the game in one line of STATE/trace.jsonl, with what came of it and on whose
behalf it was given. `cdda-agent why` reads it afterwards, so a death or a loop is looked up instead of played again."""
import json
import os
import re
import sys
import time
from functools import lru_cache
from pathlib import Path

LOOKS = re.compile(r"(state|look|inv|gear|route|overmap|recipes|find|screen|shot|weigh|messages)\b")
ILL = re.compile(r"hypovol|bleed|infect|bitten|poison|venom|winded|downed|grabbed|stunned|asleep|dehydrat|starv|parched", re.I)
PLUMBING = {"game", "guard", "machine", "part", "pilot", "skills", "mind"}  # they pass things on, and are not why
MOST, KEPT = 20_000_000, 3  # bytes in a file, and older files beside it


def bars(text):
    return text.count("|") + text.count("\\") / 2


def on_behalf():
    """The pilot's functions that led to this command, the outermost first."""
    chain, f = [], sys._getframe(1)
    while f:
        code = f.f_code
        file = Path(code.co_filename)
        if file.parent.name == "pilot" and file.stem not in PLUMBING and "<" not in code.co_name:
            name = code.co_qualname.split("<locals>.")[-1]
            kind, _, method = name.partition(".")
            chain.append(f"{file.stem}.{method if kind.lower() == file.stem else name}:{f.f_lineno}")
        f = f.f_back
    if chain:
        return " > ".join(reversed(chain[:9]))
    script = Path(sys.argv[0]).stem
    return "by hand" if script == "cdda-agent" else f"by hand, {script}"


class Recorder:
    def __init__(self, state_dir):
        self.file = Path(state_dir) / "trace.jsonl"
        self.looks, self.now = 0, {}
        for r in tail(self.file, 40):  # each command by hand is a process of its own
            self.now.update({k: r[k] for k in ("s", "clock", "pos", "hp", "foes", "ill", "carry") if k in r})

    def write(self, **r):
        try:
            if self.file.exists() and self.file.stat().st_size > MOST:
                for n in range(KEPT, 0, -1):
                    old = self.file.with_suffix(f".{n - 1}.jsonl") if n > 1 else self.file
                    if old.exists():
                        old.rename(self.file.with_suffix(f".{n}.jsonl"))
            with self.file.open("a") as f:
                f.write(json.dumps({"at": round(time.time(), 1), **r}, ensure_ascii=False) + "\n")
        except OSError:  # a full disk must not cost a life
            pass

    def note(self, text):
        """Something said or decided, between the commands."""
        self.write(s=self.now.get("s"), note=text[:600])

    def command(self, line, r):
        now = self.seen(r)
        changed = {k: v for k, v in now.items() if k not in ("s", "clock") and v != self.now.get(k) and (v or k in self.now)}
        before, self.now = self.now.get("s"), {**self.now, **now}
        wrong = r.get("error") or r.get("stopped")
        if LOOKS.match(line) and not changed and not wrong:
            self.looks += 1
            return
        said = " / ".join(r.get("messages") or [])
        menu = r.get("menu")
        title = str(menu.get("title") or menu.get("text") or "") if isinstance(menu, dict) else ""
        # what the game asks, without frame and buttons
        if r.get("category") in ("YESNO", "CANCEL_ACTIVITY_OR_IGNORE_QUERY") and r.get("windows"):
            title = re.sub(r"\(Case Sensitive\)|\[Y\]es.*|[|>│]|\s+", lambda m: " ", " ".join(map(str, r["windows"][-1].get("lines", []))))
            title = "asks: " + re.sub(" +", " ", title).strip()
        out = {"s": self.now.get("s"), "clock": self.now.get("clock"), "do": line[:200], "by": on_behalf(), "pos": self.now.get("pos"), **changed,
               "took": self.now["s"] - before if before is not None and now.get("s") is not None else None, "wrong": wrong and str(wrong)[:200],
               "said": said[-300:], "menu": title[:160] or (r.get("category") if r.get("category", "DEFAULTMODE") != "DEFAULTMODE" else ""),
               "looks": self.looks}
        self.looks = 0
        self.write(**{k: v for k, v in out.items() if v or k in changed or k == "took" and v is not None})

    @staticmethod
    def seen(r):
        """What of an answer is worth a place in the record."""
        now = {}
        if "since_start" in r:
            now["s"], now["clock"] = r["since_start"], f"{r.get('date', '').partition(', ')[2]} {r.get('time', '')}"
        if "pos" in r:
            now["pos"] = r["pos"]
        if r.get("hp"):
            now["hp"] = {part: bars(b) for part, b in r["hp"].items()}
        if "creatures" in r:
            now["foes"] = [f"{c['name']}{c['dx']:+d}{c['dy']:+d}" + (f"z{c['dz']:+d}" if c.get("dz") else "")
                           for c in r["creatures"] if c.get("attitude") == "hostile"][:6]
        if r.get("carry"):
            now["carry"] = r["carry"]
        if "effects" in r:
            now["ill"] = [e for e in r["effects"] if ILL.search(e)]
        return now


@lru_cache(None)
def recorder(state_dir):
    """One for each game, whoever asks."""
    return Recorder(state_dir)


def tail(file, count):
    """The last records, the older files included when the newest is too short."""
    lines = []
    for f in [file] + [Path(file).with_suffix(f".{n}.jsonl") for n in range(1, KEPT + 1)]:
        if len(lines) >= count or not Path(f).exists():
            break
        with open(f, "rb") as h:
            h.seek(0, os.SEEK_END)
            size, block = h.tell(), b""
            while size and block.count(b"\n") <= count - len(lines):
                step = min(size, 1 << 16)
                size -= step
                h.seek(size)
                block = h.read(step) + block
        lines = block.decode(errors="replace").splitlines()[-(count - len(lines)):] + lines
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:  # cut in the middle
            pass
    return out


# ---- reading it ----

def span(seconds):
    seconds = int(seconds)
    h, m, s = seconds // 3600, seconds // 60 % 60, seconds % 60
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def lasting(records):
    """Fill in what a record leaves out because it had not changed, and how much was lost."""
    hp, foes, ill, pos = {}, [], [], None
    for r in records:
        if "hp" in r:
            r["lost"] = {p: (hp[p], b) for p, b in r["hp"].items() if p in hp and b < hp[p]}
            hp = r["hp"]
        foes, ill = r.get("foes", foes), r.get("ill", ill)
        r["moved"], pos = pos is not None and "pos" in r and r["pos"] != pos, r.get("pos", pos)
        r["now"] = {"hp": hp, "foes": foes, "ill": ill, "pos": pos}
        core = [b for p, b in hp.items() if p in ("head", "torso")]
        r["hurt"] = bool(core and min(core) < 2.5 or any(re.search("hypovol|bleed", e, re.I) for e in ill))
    return records


def key(r):
    return r.get("note") or (r.get("do"), str(r.get("pos")), r.get("wrong"))


def folded(records, longest=12):
    """[(the records of one round, how often it came)]: what went in circles is told once."""
    keys, out, i = [key(r) for r in records], [], 0
    while i < len(records):
        best = (1, 1)
        for n in range(1, longest + 1):
            times = 1
            while keys[i + times * n:i + times * n + n] == keys[i:i + n]:
                times += 1
            if times >= 3 and times * n > best[0] * best[1]:
                best = (n, times)
        n, times = best
        out.append((records[i:i + n], times, records[i:i + n * times]))
        i += n * times
    return out


def root(by):
    """A chain without line numbers, its first and its last two links: enough to know whose idea it was."""
    links = [re.sub(r":\d+$", "", x) for x in by.split(" > ")]
    return " > ".join(links if len(links) <= 4 else links[:2] + ["…"] + links[-2:])


def standing_out(records, rounds, home):
    """What a reader would look for first."""
    out = []
    for one, times, every in rounds:
        passed = sum(r.get("took") or 0 for r in every)
        if times >= 10 and passed <= 1 and any("do" in r for r in one):
            out.append(f"in circles: {len(one)} commands ×{times} and no time passed ({one[0].get('do')}; {root(one[0].get('by', ''))})")
    walks = {}
    for r in records:
        if r["hurt"] and r["moved"]:
            far = max(abs(r["pos"][0] - home[0]), abs(r["pos"][1] - home[1])) if home else 0
            count, most = walks.get(root(r.get("by", "")), (0, 0))
            walks[root(r.get("by", ""))] = count + 1, max(far, most)
    for by, (count, far) in sorted(walks.items(), key=lambda w: -w[1][0])[:4]:
        out.append(f"walked {count}× while badly hurt" + (f", up to {far} tiles from home" if home else "") + f": {by}")
    hits = sorted((r for r in records if r.get("lost")), key=lambda r: -sum(a - b for a, b in r["lost"].values()))[:3]
    for r in sorted(hits, key=lambda r: r["at"]):
        out.append(f"{r['rel']} lost " + ", ".join(f"{p} {a:g}→{b:g}" for p, (a, b) in r["lost"].items()) +
                   f" at `{r.get('do')}`" + (f", near: {', '.join(r['now']['foes'][:3])}" if r["now"]["foes"] else ""))
    return out


def told(r, by):
    """One record as text; whose idea it was only when that changes."""
    if "note" in r:
        return [f"{r['rel']:>9}  « {r['note'][:240]}"]
    lines = [f"{'':>9}  {r['by']}"] if r.get("by") != by else []
    what = f"{r['rel']:>9}    {r['do'][:90]}"
    if r["moved"]:
        what += f"  →{r['pos'][0]},{r['pos'][1]}" + (f",{r['pos'][2]}" if r["pos"][2] else "")
    if r.get("lost"):
        what += "  HP " + ", ".join(f"{p} {a:g}→{b:g}" for p, (a, b) in r["lost"].items())
    if "foes" in r:
        what += f"  [{', '.join(r['foes']) or 'nobody near'}]"
    if "ill" in r:
        what += f"  ({', '.join(r['ill']) or 'nothing wrong'})"
    if r.get("menu"):
        what += f"  menu: {r['menu'][:160]}"
    if r.get("wrong"):
        what += f"  ✗ {r['wrong'][:120]}"
    if r.get("said"):
        what += f"  “{r['said'][-160:]}”"
    return lines + [what]


def why(state_dir, count=60, seconds=None, pattern=None):
    """The last of the record as text: what stands out, then every command, its times counted back from the end."""
    records = tail(Path(state_dir) / "trace.jsonl", 200_000 if seconds else max(count, 400) if pattern else count)
    if not records:
        return "nothing is recorded yet"
    runs = [[]]  # a save that was loaded again sets the clock back
    for r in records:
        if runs[-1] and r.get("s") is not None and r["s"] < (runs[-1][-1].get("s") or 0) - 1:
            runs.append([])
        runs[-1].append(r)
    for run in runs:
        end = next((r["s"] for r in reversed(run) if r.get("s") is not None), 0)
        for r in run:
            ago = end - r["s"] if r.get("s") is not None else None
            r["ago"], r["rel"] = ago, "" if ago is None else f"-{span(ago)}"
    if seconds:
        runs = [[r for r in runs[-1] if r["ago"] is None or r["ago"] <= seconds]]
    try:
        home = json.loads((Path(state_dir) / "base.json").read_text())
    except (OSError, ValueError):
        home = None
    out = []
    for i, run in enumerate(runs):
        lasting(run)
        if pattern:
            run = [r for r in run if re.search(pattern, json.dumps(r, ensure_ascii=False), re.I)]
            if not run:
                continue
        rounds = folded(run)
        last = next((r for r in reversed(run) if r.get("clock")), {})
        out.append(f"== {len(run)} records up to {last.get('clock', '?')}" + (", then an earlier moment was loaded" if i < len(runs) - 1 else ""))
        out += ["  ! " + x for x in standing_out(run, rounds, home)]
        by = None
        for one, times, every in rounds:
            for r in one:
                out += told(r, by)
                by = r.get("by", by)
            if times > 1:
                passed = sum(r.get("took") or 0 for r in every)
                out.append(f"{'':>9}    … {'these ' + str(len(one)) if len(one) > 1 else 'the same'} ×{times}, " +
                           (f"{span(passed)} passed" if passed else "no time passed"))
    return "\n".join(out) or "nothing like that in the record"

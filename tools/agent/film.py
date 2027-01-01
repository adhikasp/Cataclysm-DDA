#!/usr/bin/env python3
"""Makes a captioned video of what `cdda-agent film DIR` recorded.

  uv run --no-project --with pillow python film.py DIR OUT.mp4 [--day "Jul 28"] [--fps 24] [--still N]

On the left the game, on the right what the survivor is doing, who decided that (a fixed rule, the decision model, or whoever
watches), how the survivor is, and the way walked so far. At every decision of the watcher's the picture stands still for long
enough to read the reason. --still N writes only the Nth picture, as OUT.
"""
import argparse
import json
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # enough for the story alone, as in the tests
    Image = ImageDraw = ImageFont = None

W, H, MAP_W = 1920, 1080, 1240
GAME = (51, 40, 877, 760)  # the part of the game's picture to show, with the survivor in the middle
SURVIVOR = 381  # how far down in the game's picture
FULL, FASTER = 6, 8  # after so many pictures at one spot with nobody about, only every eighth is shown
X, RIGHT = MAP_W + 32, W - 32
SURFACE, LINE, INK, DIM = "#191919", "#383838", "#efefef", "#9c9c9c"
BY = {"rule": ("#9c9c9c", "Fixed rule"), "model": ("#338ced", "Decision model"), "watcher": ("#e76624", "{watcher}")}
GOOD, WARNING, CRITICAL = "#0aac23", "#fbb315", "#e5484d"

# What each state of the autopilot is, for somebody who does not know it.
STATES = {
    "Breath": "Catching breath", "Parched": "Getting water first", "Undressed": "Dressing again", "Leftovers": "Going back for things left behind",
    "Overloaded": "Lightening the load", "Homeward": "Heading home", "Laden": "Putting the loot away", "Hurt": "Resting to heal",
    "Hungry": "Eating and drinking", "StayIn": "Staying in", "Errand": "Choosing an errand", "Siege": "Thinning out the dead at the door",
    "Unready": "Getting fit for a trip", "Trip": "Choosing a trip", "Needs": "Eating and drinking", "Tired": "Going to sleep", "Train": "Practising",
    "Wait": "Waiting", "progress": "Taking stock", "health": "Checking on health", "dead weight": "Sorting the pack", "the kit": "Sorting the pack",
    "clothes for the weather": "Changing clothes", "fire watch": "Looking for fire", "outfit": "Making gear", "care": "Washing and care",
    "gear": "Choosing gear", "lamp": "Trying the lamp", "report": "Taking stock", "people": "Seeing to people", "water": "Seeing to water",
    "cooking": "Cooking", "the dead about the house": "Making sure the dead stay dead"}
KINDS = {"move": "fight", "way": "the way", "day": "errand", "pick_on": "foraging", "fight_or_leave": "fight", "meet": "stranger"}


@lru_cache(None)
def font(size, bold=False):
    f = ImageFont.truetype("/usr/share/fonts/inter/InterVariable.ttf", size)
    f.set_variation_by_axes([min(size, 32), 650 if bold else 430])
    return f


@lru_cache(4096)
def wrapped(text, f, width, most):
    lines, line = [], ""
    for word in text.split():
        if line and f.getlength(f"{line} {word}") > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    lines.append(line)
    if len(lines) > most:
        lines = lines[:most]
        while lines[-1] and f.getlength(lines[-1] + " …") > width:
            lines[-1] = lines[-1].rpartition(" ")[0]
        lines[-1] += " …"
    return lines


def write(d, x, y, text, size, fill=INK, bold=False, width=RIGHT - X, most=1):
    """@return where the next line would begin"""
    for line in wrapped(text, font(size, bold), width, most):
        d.text((x, y), line, fill, font(size, bold))
        y += round(size * 1.3)
    return y


def plain(text):
    """Without the signs the game puts before names, and only what matters most of a long explanation."""
    text = re.sub(r"(?<!\S)(?:[|\\/.]{1,2}|\++) (?=\w)|⁺", "", text or "")
    text = re.sub(r"(?i)fetch what is his own and was put down: ", "Fetch back: ", text)
    return re.split(r"; |: (?=about|\d|for two)|: [\w ]+, now \d| by day \(| \(without|, its health is|, \d+ map tiles? (?:\w+ )?from home", text)[0].strip()


def upper(text):
    return text[:1].upper() + text[1:]


def bars(text):
    return sum({"|": 1, "\\": .5}.get(ch, 0) for ch in text)


class Story:
    """What the captions say, kept up to date from what the autopilot and the watcher noted."""

    def __init__(self, watcher):
        self.watcher = watcher
        self.doing, self.why, self.feed, self.card = "", "", [], None
        self.state = self.asked = None

    def decided(self, by, text, more=""):
        if self.feed and self.feed[-1][:2] == (by, text):
            self.feed.pop()
        self.feed = [*self.feed[-7:], (by, text, more)]

    def overruled(self, kind):
        """What was chosen for this question did not count: the watcher was asked after all."""
        if self.asked == (kind, len(self.feed)) and self.feed:
            self.feed.pop()

    def hear(self, e):
        """@return for how many seconds the picture should stand still"""
        if "state" in e:
            self.state = e
            self.doing = STATES.get(e["state"], upper(e["state"]))
            self.why = "" if e["why"] == "due" else upper(plain(e["why"]))
        elif "by_hand" in e:
            self.doing, self.why, self.state = upper(e["by_hand"]), "played by hand", None
            self.decided("watcher", upper(e["by_hand"]), "by hand")
            self.card = ("", upper(e["by_hand"]), "")
            return 1 + len(e["by_hand"]) / 30
        elif "choice" in e:
            return self.choice(e)
        elif line := re.match(r"--- .*?[AP]M: (.*)", e.get("text", "")):
            self.doing = upper(plain(line[1]))
        elif re.match(r"(cooked|had|treated|took|washed|encounter|fight|wearing|dropping|armed)\b", e.get("text", "")):
            self.why = upper(plain(re.sub(r" \((model|wait|hit|\w+ \d+x).*", "", e["text"])))
        return 0

    def choice(self, e):
        told = upper(plain(e["told"] or e["choice"] or "nothing"))
        what = KINDS.get(e["kind"], e["kind"])
        if e["kind"] in ("day", "trip") and e["by"] != "rule" and e["choice"] not in ("stop", "go"):
            self.doing, self.why, self.state = told, "", None
        if e["by"] == "watcher":
            self.overruled(e["kind"])
            self.decided("watcher", told, e["note"])
            asked, unsure = re.split(r" \(the model ", e["asked"])[0], re.search(r"\(the model leans to .*?(\d+%) sure", e["asked"])
            asked = re.split(r"(?<=\?) ", plain(asked))[0]
            self.card = (upper(re.sub(r"(?<=[a-z])_(?=[a-z\d])", " ", asked)) + (f" The decision model was only {unsure[1]} sure." if unsure else ""), told, upper(e["note"]))
            return min(6, 1.5 + len(" ".join(self.card)) / 45)
        if e["by"] == "rule" and e["leans"]:
            return 0  # too unsure: the watcher's answer comes next
        self.decided(e["by"], told, f"{what}, {e['sure']:.0%} sure" if e["by"] == "model" else what)
        self.asked = e["kind"], len(self.feed)
        return 0 if e["kind"] == "move" else .7

    def seen(self, frame):
        """A picture was taken: only now is it known that the state was more than a passing look."""
        self.asked = None
        if self.state:
            self.decided("rule", self.doing, self.why if self.state["why"] != "due" else "")
            self.state = None
        if frame["asleep"]:
            self.doing, self.why = "Sleeping", ""


def meter(d, x, y, width, name, share, told, low=.5, lowest=.25, turned=False):
    bad = 1 - share if turned else share
    write(d, x, y, name, 22, DIM)
    d.text((x + width, y), told, INK, font(22, True), anchor="ra")
    d.rounded_rectangle((x, y + 33, x + width, y + 43), 5, LINE)
    if share > .02:
        d.rounded_rectangle((x, y + 33, x + max(10, width * min(1, share)), y + 43), 5, CRITICAL if bad < lowest else WARNING if bad < low else GOOD)


def way(d, box, trail, extent, home):
    """Where the survivor walked so far."""
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, 8, "#0b0b0b")
    left, top, right, bottom = extent
    scale = min((x1 - x0 - 32) / max(60, right - left), (y1 - y0 - 60) / max(60, bottom - top))

    def at(p):
        return (x0 + x1) / 2 + (p[0] - (left + right) / 2) * scale, (y0 + 28 + y1) / 2 + (p[1] - (top + bottom) / 2) * scale
    if len(trail) > 1:
        d.line([at(p) for p in trail], "#338ced", 3, "curve")
    if home:
        hx, hy = at(home)
        d.polygon([(hx - 9, hy), (hx, hy - 10), (hx + 9, hy)], INK)
        d.rectangle((hx - 6, hy, hx + 6, hy + 7), INK)
    x, y = at(trail[-1])
    d.ellipse((x - 8, y - 8, x + 8, y + 8), "#e76624", "#0b0b0b", 2)
    write(d, x0 + 12, y0 + 8, "The way so far", 18, DIM)


def picture(folder, frame, story, trail, extent, home, card):
    page = Image.new("RGB", (W, H), SURFACE)
    with Image.open(folder / frame["frame"]) as game:
        page.paste(game.convert("RGB").crop(GAME).resize((MAP_W, H), Image.Resampling.LANCZOS), (0, 0))
    d = ImageDraw.Draw(page, "RGBA")
    x, y = MAP_W / 2, H * (SURVIVOR - GAME[1]) / (GAME[3] - GAME[1])
    if not frame["asleep"]:
        d.ellipse((x - 40, y - 40, x + 40, y + 40), None, "#0b0b0b", 7)
        d.ellipse((x - 38, y - 38, x + 38, y + 38), None, BY["watcher"][0], 4)
    clock = re.sub(r":\d\d ?(?=[AP]M)", " ", frame["time"])
    d.text((X, 20), clock, INK, font(64, True))
    d.text((RIGHT, 32), re.sub(r"^\w+, ", "", frame["date"]), INK, font(26), anchor="ra")
    d.text((RIGHT, 66), f"{frame['weather']}, {'outside' if frame['outside'] else 'inside'}", DIM, font(24), anchor="ra")

    y = write(d, X, 118, story.doing or "Getting started", 36, bold=True, most=2)
    write(d, X, y + 2, story.why, 24, DIM, most=2)
    if frame["enemies"]:
        told = f"{frame['enemies']} enem{'y' if frame['enemies'] == 1 else 'ies'} in view"
        d.rounded_rectangle((24, 24, 64 + font(28, True).getlength(told), 76), 10, CRITICAL)
        d.text((44, 33), told, "#ffffff", font(28, True))

    d.line((X, 292, RIGHT, 292), LINE, 2)
    write(d, X, 304, "Who decided", 22, DIM)
    y = 340
    for by, text, more in story.feed[::-1]:
        lines, note = wrapped(text, font(25), RIGHT - X - 28, 2), []
        if by == "watcher":  # the reason is a sentence or two: below, not behind the name
            note, more = wrapped(upper(more), font(20), RIGHT - X - 28, 3) if more else [], ""
        end = y + 24 + 33 * len(lines) + 26 * len(note)
        if end > 690:
            break
        colour, name = BY[by]
        d.rounded_rectangle((X, y + 3, X + 8, end), 4, colour)
        write(d, X + 24, y, name.format(watcher=story.watcher) + (f" · {more}" if more else ""), 20, DIM, width=RIGHT - X - 28)
        y = write(d, X + 24, y + 26, text, 25, width=RIGHT - X - 28, most=2)
        for line in note:
            y = write(d, X + 24, y, line, 20, DIM)
        y += 12

    d.line((X, 700, RIGHT, 700), LINE, 2)
    hp = {k: bars(v) for k, v in frame["hp"].items()}
    worst, half = min(hp, key=hp.get), (RIGHT - X - 32) // 2
    load = int(frame["carry"].rstrip("%"))
    meter(d, X, 714, half, "Health", sum(hp.values()) / len(hp) / 5, f"{sum(hp.values()) / len(hp) / 5:.0%}")
    meter(d, X + half + 32, 714, half, "Breath", bars(frame["stamina"]) / 5, f"{bars(frame['stamina']) / 5:.0%}")
    meter(d, X, 772, half, "Focus", frame["focus"] / 100, str(frame["focus"]))
    meter(d, X + half + 32, 772, half, "Load", load / 100, f"{load}%", .2, 0, True)
    needs = [frame["hunger"], frame["thirst"], frame["tiredness"], frame["pain"], "" if frame["warmth"] == "Comfortable" else frame["warmth"],
             frame["weight_feeling"], f"{worst} hurt worst" if hp[worst] < 4 else ""]
    write(d, X, 828, " · ".join(n.strip("!") for n in needs if n), 22, most=1)

    way(d, (X, 866, X + 300, 1060), trail, extent, home)
    y = 866
    for m in dict.fromkeys(re.sub(r"^[\d:]+ ?[AP]M ", "", m) for m in frame["messages"]):
        lines = wrapped(plain(m), font(20), RIGHT - X - 324, 3)
        if y + 26 * len(lines) > 1064:
            break
        y = write(d, X + 324, y, plain(m), 20, DIM, width=RIGHT - X - 324, most=3) + 6

    if card:
        question, answer, note = card
        text = [(question, 24, DIM, False, 2)] * bool(question) + [(answer, 34, INK, True, 2)] + [(note, 28, INK, False, 3)] * bool(note)
        high = 82 + sum(round(size * 1.3) * len(wrapped(t, font(size, bold), MAP_W - 160, most)) + 8 for t, size, _c, bold, most in text)
        d.rounded_rectangle((40, H - 40 - high, MAP_W - 40, H - 40), 16, (25, 25, 25, 238))
        d.rounded_rectangle((40, H - 40 - high, 52, H - 40), 6, BY["watcher"][0])
        y = write(d, 80, H - 20 - high, f"{story.watcher} decides", 26, BY["watcher"][0], True) + 8
        for t, size, colour, bold, most in text:
            y = write(d, 80, y, t, size, colour, bold, MAP_W - 160, most) + 8
    return page


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def last_told(frames):
    """Without what was undone by going back to an older save."""
    kept = []
    for f in frames:
        while kept and kept[-1]["since_start"] >= f["since_start"]:
            kept.pop()
        kept.append(f)
    return kept


def with_clock(frames):
    """The survivor does not always carry a clock; the seconds since the start tell how late it was."""
    offset = None
    for f in frames:
        if t := re.match(r"(\d+):(\d\d):(\d\d) ?([AP])M", f["time"]):
            offset = (int(t[1]) % 12 + 12 * (t[4] == "P")) * 3600 + int(t[2]) * 60 + int(t[3]) - f["since_start"]
        elif offset is not None:
            at = (offset + f["since_start"]) % 86400
            f["time"] = f"{at // 3600 % 12 or 12}:{at // 60 % 60:02}:{at % 60:02} {'AP'[at >= 43200]}M"
    return frames


def shots(frames, said, watcher, fps, day=None):
    """What to show, one after the other. @return [(frame, story, trail, card, for how many pictures)]"""
    story, trail, said, before = Story(watcher), [], sorted(said, key=lambda e: e["at"]), None
    idle = 0
    for f in frames:
        while said and said[0]["at"] <= f["at"]:
            e = said.pop(0)
            hold = story.hear(e)
            if hold and before and (not day or day in before["date"]):
                yield before, story, trail, story.card, round(hold * fps)
            story.card = None
        story.seen(f)
        idle = idle + 1 if before and before["pos"] == f["pos"] and not f["enemies"] and not f["asleep"] else 0
        before = f
        if day and day not in f["date"]:
            continue
        if not trail or trail[-1] != f["pos"][:2]:
            trail.append(f["pos"][:2])
        if idle <= FULL or idle % FASTER == 0:
            yield f, story, trail, None, 1


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=Path)
    a.add_argument("out", type=Path)
    a.add_argument("--day", help="only this one, such as 'Jul 28'")
    a.add_argument("--fps", type=int, default=24)
    a.add_argument("--still", type=int)
    a.add_argument("--watcher", default="Claude", help="who answers what the autopilot hands back")
    a.add_argument("--home", help="X,Y")
    a = a.parse_args()
    frames = with_clock(last_told(read(a.folder / "frames.jsonl")))
    shown = [f["pos"] for f in frames if not a.day or a.day in f["date"]]
    if not shown:
        sys.exit("no pictures of that day")
    xs, ys = [p[0] for p in shown], [p[1] for p in shown]
    extent = min(xs), min(ys), max(xs), max(ys)
    home = [int(v) for v in a.home.split(",")] if a.home else None
    out = None
    if a.still is None:
        out = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(a.fps), "-i", "-",
                                "-c:v", "libx264", "-preset", "medium", "-crf", "25", "-pix_fmt", "yuv420p", "-movflags", "+faststart", a.out],
                               stdin=subprocess.PIPE)
    count = 0
    for i, (f, story, trail, card, times) in enumerate(shots(frames, read(a.folder / "said.jsonl"), a.watcher, a.fps, a.day)):
        count += times
        if out:
            out.stdin.write(picture(a.folder, f, story, trail, extent, home, card).tobytes() * times)
        elif i == a.still:
            picture(a.folder, f, story, trail, extent, home, card).save(a.out)
            return
    if out:
        out.stdin.close()
        if out.wait():
            sys.exit("ffmpeg failed")
    print(f"{count} pictures, {count / a.fps:.0f} s")


if __name__ == "__main__":
    main()

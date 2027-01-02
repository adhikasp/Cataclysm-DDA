"""Work that takes its time: it goes on through the game's questions and is taken up again after a danger."""
import re

from .part import Alarm, Part, Stop


class Work(Part):
    """Work that takes its time."""

    def start(self):
        self.missing = ""  # what the last piece of work lacked

    def heed(self, asked, s):
        """Blows at the very door he sits behind end whatever he does there, sleep too; those farther off do not."""
        if asked.startswith("Heard") and self.machine.heeds_alarms() and self.refuge.pressed(s):
            self.game.ask("act YES")
            raise Alarm("the door he sits behind is being beaten down")

    def activity(self, line, other="stop", until="DEFAULTMODE"):
        """Do something long, going on through its questions unless an enemy is close. It is done when @p until is shown.
        Any other question is left to the caller, or refused with other="no"."""
        for _ in range(4):
            self.disturbed = False
            done = self.long_work(line, other, until)
            if done or not self.disturbed or not re.match("wear |takeoff |use in progress ", line):
                break
        return done

    KNOWN = re.compile("dangerously dehydrated|at risk of starving", re.I)  # he knows, and waits all the same

    def long_work(self, line, other, until):
        self.body.in_need = self.kitchen.too_full = False
        self.missing = ""
        r, no_vessel = self.game.past_mate(line, self.game.ask(line)), False
        # a wound that bleeds hurts by itself, and half a bandage stops nothing
        staunching = re.match("pick .*(staunch|emergency bandage|pressure)", line, re.I)
        waiting = re.match("pick (1 hour|30 minutes)|pick Wait ", line)  # with one beating at the wall it is asked every second
        for _ in range(300 if staunching or waiting else 60):
            self.game.messages += r.get("messages", [])
            where = r.get("category", "DEFAULTMODE")
            if where in ("DEFAULTMODE", until):
                self.missing = " ".join((r.get("cannot_make") or {}).values())
                # a walk that broke off on its way is not done, though the command itself went well: halfway to three planks in the
                # next room a biter came into view far off, and "nothing like that on your own tile" was told as no planks there
                if not (line.startswith("goto") and re.search("interrupted|hostile|you were hurt", str(r.get("stopped")))):
                    return r["ok"]
                if self.guard.threats(s := self.game.ask("state")):
                    self.disturbed = True
                    self.guard.settle(line, {**s, "stopped": r["stopped"]})
                return False
            if where == "UILIST":
                asked = str(r.get("menu", ""))
                if "Treat which wound" in asked and line.startswith("pick "):  # it lies over the work, which begins once it is shut
                    r = self.game.ask("act QUIT")
                    continue
                # out of breath, half built already, or a step of a craft
                for choice in ("Continue after a break", "Resume", "Wait for it to finish",
                               "Put it down and start working", "Pour into a container",
                               "Read once", "makeshift bandage", "liquid soap", "soap bar",  # which one to use up
                               "Pour on the ground"):
                    if choice == "Pour into a container" and no_vessel:
                        continue
                    r = self.game.ask(f"pick {choice}")
                    if r["ok"]:
                        break
                else:
                    if "Use which" in asked:
                        r = self.game.ask("pick 0")
                        continue
                    if other == "stop" and "hat to do with" in str(r.get("menu", "")):
                        raise Stop("the game asks where to put it, see `state`")
                    self.game.ask("act QUIT")
                    return False
            elif where == "CANCEL_ACTIVITY_OR_IGNORE_QUERY":
                asked = self.game.question(r)
                if staunching and "were attacked" not in asked and not self.foes.hostiles(self.game.ask("state"), 3):
                    r = self.game.ask("act NO")
                    continue
                # the reply to a question holds no creatures, and what attacks in the dark is not in sight; a "biter" afar is no bite
                if re.search(r"\b(hurts?|attack\w*|bit(es?|ten)?|grab\w*)\b", asked, re.I) or self.guard.threats(self.game.ask("state")):
                    self.game.ask("act YES")
                    self.disturbed = True
                    self.guard.settle(line, {**self.game.ask("state"), "stopped": "you were hurt"})
                    self.disturbed = True  # the work done after that fight, pulping, took it back
                    return False
                if (foul := re.search(r"You stand in ([^!]*)!", asked)) and self.air.GAS.match("DANGER: " + foul[1]):
                    self.game.ask("act YES")
                    self.disturbed = True
                    self.air.clear_out(sure=True)
                    return False
                if "before going on" in asked:
                    self.game.ask("act YES")
                    self.body.in_need = True
                    return False
                self.heed(asked, self.game.ask("state"))
                if self.house.storm_at_work():
                    self.game.ask("act YES")
                    return False
                # IGNORE silences this kind of warning until the activity ends, so never for noise or an attack. But thirst and hunger
                # are told every turn, and a rest of half an hour was over after the 300th time: five minutes
                r = self.game.ask("act IGNORE" if waiting and self.KNOWN.search(asked) else "act NO")
            elif where == "DIRECTION" and no_vessel:  # every bottle is full: onto the ground where he stands
                r = self.game.ask("act pause")
                self.game.say("no bottle was left for it: poured on the ground")
            elif where == "POPUP_WAIT":  # why it cannot go on
                text = " ".join((r.get("windows") or [{}])[-1].get("lines", []))
                r = self.game.dismiss()
                no_vessel |= "suitable container" in text
                if "don't have the required" in text:
                    raise Stop(re.sub(r"\s+", " ", text).strip())
                if re.search("necessary tools|can't continue crafting", text):  # the fire went out: whoever called lights it again
                    self.missing = re.sub(r"\s+", " ", text).strip()
                    return False
            elif where == "YESNO" and re.search("Stop (waiting|resting)", self.game.question(r)):  # tired: go to bed
                self.game.ask("act YES")
                return False
            elif where == "YESNO" and "Stop practicing" in self.game.question(r):  # the next level is another lesson, with a fresh mind
                r = self.game.ask("act YES")
            elif where == "YESNO" and "Keep practicing" in self.game.question(r):  # one lesson at a time, or hours go by with a tired mind
                r = self.game.ask("act NO")
            elif where == "YESNO" and "continue crafting" in self.game.question(r):  # at hand, or it would not ask
                r = self.game.ask("act YES")
            elif where == "YESNO" and "Really step into" in self.game.question(r):
                r = self.game.step_into(r)
            elif where == "INVENTORY" and "Select tinder" in str(lines := self.game.ask("screen").get("text")):  # a flint and steel asks once begun
                r = self.game.ask("act CONFIRM")
            elif where == "INVENTORY" and re.search(r"Pour .* into", str(lines)):
                r = self.water.pour(lines)
            elif other == "no" and where == "INVENTORY":  # eaten, and back in the menu
                self.game.close()
                return True
            elif other == "no":
                self.kitchen.too_full = "full already" in self.game.question(r)
                if not self.game.ask("act NO")["ok"]:
                    self.game.ask("act QUIT")
                return False
            else:
                self.game.check_alive()
                raise Stop(f"the game asks something ({where}), see `state`")
        return False

    def wait(self, minutes):
        """Let so much time pass, half an hour or an hour; answers whether any did. Without a watch the game offers
        heartbeats in place of minutes, and the list is another one: for weeks a rest was no rest."""
        self.house.own_door()
        since = self.game.state()["since_start"]
        end = since + 60 * minutes - 60
        hour = minutes >= 60
        for _ in range(4):
            r = self.game.ask("act wait")
            if "Wait a while" in str(r.get("menu")):
                r = self.game.ask("pick Wait a while")
            if not r.get("menu"):
                done = False
            else:
                watch = not re.search("heartbeats", str(r["menu"]))
                done = self.activity("pick " + (("1 hour" if hour else "30 minutes") if watch else "Wait 1800 heartbeats"))
            s = self.game.state()
            if s.get("category", "DEFAULTMODE") != "DEFAULTMODE":
                self.game.close()
            if not done or s["since_start"] >= end:
                break
        if self.game.state()["since_start"] == since:
            self.game.do("act pause 30")
        return self.game.state()["since_start"] > since

    def undisturbed(self, line, times=8, again=None, back=None):
        """An activity that is taken up again after each fight, with another command if given, and where it was begun. But a walk
        that drove him back into the den is not: the same walk leads to the same enemies."""
        hid = self.combat.sheltered
        for _ in range(times):
            if self.activity(line):
                return True
            if self.house.sheltering or self.refuge.refused and line.startswith("goto") or "continue crafting" in self.missing:
                return False
            if line.startswith("goto") and self.combat.sheltered != hid and self.house.in_den(self.game.ask("state")):
                return False
            line = again or line
            if self.body.in_need:
                self.body.needs()
            if back:
                back()
        return False

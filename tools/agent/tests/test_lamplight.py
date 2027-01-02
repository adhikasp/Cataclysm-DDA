"""Practice by lamplight: in a cellar after sunset, and with a battery that is nearly empty."""
import unittest

from tests.fake import Game, pilot


class Cellar(Game):
    """A cellar that is black but for the lamp, which needs a good battery to be of any use."""

    def __init__(self, charge=50, spares=(50, 0), **state):
        super().__init__(pos=[100, 100, -1], light="very dark", **state)
        self.charge, self.spares, self.on, self.mark = charge, spares, False, None

    def __call__(self, line):
        r = super().__call__(line)
        said = []
        if line == "inv":
            return {**r, "inventory": [f"flashlight ({'on' if self.on else 'off'})"]}
        if line.startswith("use flashlight ("):
            self.on = line.endswith("(off")
            said = [f"You turn the flashlight {'on' if self.on else 'off'}."]
        self.s["light"] = "bright" if self.on and self.charge > 11 else "very dark"
        if line == "reload flashlight (off":
            self.mark = 0
        elif line == "act UP":
            self.mark = (self.mark + 1) % len(self.spares)
        elif line in ("act CONFIRM", "act QUIT") or self.mark is None:
            if line == "act CONFIRM":
                self.charge = self.spares[self.mark]
            self.mark = None
            return {**r, "light": self.s["light"], "messages": said}
        rows = [f"medium battery ({n}/56 kJ)  linoleum tile  190" for n in self.spares]
        return {**r, "category": "INVENTORY", "text": [f"Reload flashlight (off) ({self.charge}/56)", "Choose ammo to reload", *rows],
                "highlighted": [rows[self.mark]]}


class Lamplight(unittest.TestCase):
    def test_a_good_lamp_is_left_alone(self):
        game = Cellar()
        pilot(game).gear.flashlight(True)
        self.assertEqual(game.s["light"], "bright")
        self.assertNotIn("reload flashlight (off", game.asked)

    def test_a_faded_lamp_gets_the_fullest_battery(self):
        game = Cellar(charge=5, spares=(0, 40))
        p = pilot(game)
        p.gear.flashlight(True)
        self.assertEqual((game.charge, game.s["light"], p.gear.torch), (40, "bright", True))

    def test_it_is_not_changed_for_an_empty_one_and_goes_off(self):
        game = Cellar(charge=5, spares=(0, 0))
        p = pilot(game)
        p.gear.flashlight(True)
        self.assertEqual((game.charge, game.on, p.gear.torch), (5, False, False))

    def test_a_question_to_the_agent_does_not_light_a_second_lamp(self):
        game = Cellar()
        p = pilot(game)
        p.notes.base_file.write_text("[100, 100, -1]")
        with p.gear.lamp_at_home():
            p.gear.torch = None  # as load_notes leaves it after an answer
            with p.gear.lamp_at_home():
                pass
            self.assertTrue(game.on)  # the inner one did not light it, so it does not put it out
        self.assertFalse(game.on)
        self.assertEqual([line for line in game.asked if line.startswith("use flashlight")], ["use flashlight (off", "use flashlight (on"])

    def test_a_lamp_left_burning_goes_out_after_the_next_task(self):
        game = Cellar()
        game.on, game.s["light"] = True, "bright"
        p = pilot(game)
        p.notes.base_file.write_text("[100, 100, -1]")
        with p.gear.lamp_at_home():
            self.assertTrue(game.on)
        self.assertFalse(game.on)

    def evening(self, hour):
        game = Cellar()
        game.minutes = hour * 60
        p = pilot(game)
        p.notes.base_file.write_text("[100, 100, -1]")
        p.walking.climb = lambda s, z: None  # upstairs is no better: he is still in the dark
        seen = []
        p.learning.lessons = lambda s, store: seen.append(game.s["light"]) or []
        p.learning.train()
        return seen, game

    def test_practice_after_sunset_and_at_night(self):
        for hour in (21, 23):  # the first still counts as day by the clock
            seen, game = self.evening(hour)
            self.assertEqual(seen, ["bright"], hour)
            self.assertFalse(game.on, hour)

    def test_a_full_battery_stays_in_and_a_fuller_one_goes_in(self):
        for charge, spares, after in ((50, (20, 50), 50), (10, (20, 50), 50), (0, (0, 0), 0)):
            game = Cellar(charge=charge, spares=spares)
            p = pilot(game)
            p.gear.ready_lamp()
            self.assertEqual((game.charge, game.on, bool(p.gear.no_lamp)), (after, False, not after), (charge, spares))


class GasLamp(Game):
    """An empty flashlight, a phone without charge, and a full acetylene lamp that asks back before it goes out."""
    on = False

    def __call__(self, line):
        r = super().__call__(line)
        if line == "inv":
            return {**r, "inventory": [f"++ vest > 9 items [6.1 of 15.5 L]: |\\ hammer, acetylene lamp ({'on' if self.on else 'off'}), ++ tourniquet",
                                       "belt: flashlight (off)"]}
        if line == "use flashlight (off":
            return {**r, "messages": ["The flashlight has 0 charges but needs 1."]}
        if line == "use acetylene lamp (off":
            self.on = True
        if line == "use acetylene lamp (on":
            return {**r, "category": "UILIST", "menu": {"entries": ["1: Turn off", "2: Start a fire"]}}
        if line == "pick Turn off":
            self.on = False
        return r


class OtherLamps(unittest.TestCase):
    def test_what_else_burns_is_lit_and_put_out(self):
        game = GasLamp(light="very dark")
        p = pilot(game)
        p.gear.flashlight(True)
        self.assertEqual((game.on, p.gear.torch, p.gear.no_lamp), (True, "acetylene lamp", False))
        p.gear.torch = None  # as after a question to the agent
        p.gear.flashlight(False)
        self.assertEqual((game.on, p.gear.torch), (False, False))

    def test_the_menu_of_an_empty_lantern_is_closed(self):
        """Its "Turn on" is greyed out, and with the menu open he could make no bandages."""
        menu = {"category": "UILIST", "menu": {"entries": ["1: Turn on (disabled)", "2: Cancel"]}}

        class Empty(Game):
            open = False

            def __call__(self, line):
                r = super().__call__(line)
                self.open = line == "use electric lantern (off" or self.open and line != "act QUIT"
                return {**r, "inventory": ["electric lantern (off)"], **(menu if self.open else {})}

        game = Empty(light="very dark")
        self.assertFalse(pilot(game).gear.light_other(True))
        self.assertFalse(game.open)


if __name__ == "__main__":
    unittest.main()

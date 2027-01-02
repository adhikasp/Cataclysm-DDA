"""Famished and parched at once: one glass of water and the game no longer calls him hungry, so he went without the meal."""
import unittest

from pilot.part import Stop
from pilot.refuge import Recovering

from tests.fake import Game, pilot


class Meals(unittest.TestCase):
    def setUp(self):
        self.game = Game(hunger="Famished", thirst="Dehydrated")
        self.p = pilot(self.game)
        self.had, self.food, self.water = [], 9, 9
        self.p.notes.at_base = lambda: True
        self.p.kitchen.consume = self.consume
        self.p.body.bandages = lambda n: None

    def consume(self, drink):
        self.p.kitchen.too_full = len(self.had) >= 6  # a stomach holds six
        if self.p.kitchen.too_full or not (self.water if drink else self.food):
            return None
        self.water, self.food = self.water - drink, self.food - (not drink)
        self.had.append("water" if drink else "food")
        self.game.s["hunger"] = ""  # one glass does that in the real game
        return self.had[-1]

    def test_eats_and_drinks_by_turns(self):
        for meal in (self.p.kitchen.eat_up, self.p.body.meet_needs):
            with self.subTest(meal.__name__):
                self.had.clear()
                self.game.s["hunger"] = "Famished"
                meal()
                self.assertEqual(self.had, ["water", "food"] * 3)

    def test_drinks_on_when_there_is_no_food(self):
        self.food = 0
        self.p.kitchen.eat_up()
        self.assertEqual(self.had, ["water"] * 6)

    def test_does_not_drink_without_thirst(self):
        self.game.s["thirst"] = ""
        self.food = 2
        self.p.kitchen.eat_up()
        self.assertEqual(self.had, ["food"] * 2)


class Parched(unittest.TestCase):
    """Aug 10: Dehydrated in the den, canned fruit at his feet, and "nothing at hand": the house had been looked through before,
    for water, and a big breakfast counted as a full stomach though he was famished again by the evening."""
    MENU = ["| Food                    CALORIES    QUENCH    JOY/MAX    HEALTH    SHELF LIFE    VOLUME |",
            "|   canned fruit              +275        +3        +1              indefinite     0.25L |"]

    def tried(self, drink, today, **state):
        p, took = pilot(Game(**state)), []
        ask = p.game.ask
        menu = [f"| Today: {today} kcal |"] + self.MENU
        p.game.ask = lambda line, *a, **k: {"category": "INVENTORY", "text": menu} if line == "act eat" else ask(line, *a, **k)
        p.game.choose = lambda name, r, take=False: took.append(name) or False
        p.kitchen.consume(drink)
        return took

    def test_the_food_is_counted_only_where_the_menu_reaches_it(self):
        """Aug 11: beside the store, two steps from the cupboard, the menu was empty, and the house had "0 portions of food"."""
        for beside, portions in ((1, 9), (0, 1)):
            p = pilot(Game(pos=[100 + beside, 100, 0]))
            p.notes.base_tile = lambda: [100, 100, 0]
            p.notes.trips["portions"] = 9
            ask, menu = p.game.ask, [] if beside else self.MENU
            p.game.ask = lambda line, *a, **k: {"category": "INVENTORY", "text": menu} if line == "act eat" else ask(line, *a, **k)  # noqa: B023
            self.assertEqual(portions, p.kitchen.food_left())

    def test_the_famished_eat_whatever_breakfast_was(self):
        self.assertTrue(self.tried(False, 4100, hunger="Famished", thirst="Dehydrated"))
        self.assertTrue(self.tried(False, 4100, hunger="Hungry", thirst="", weight_feeling="Underweight"))
        self.assertFalse(self.tried(False, 4100, hunger="Hungry", thirst=""))

    def test_a_dry_house_is_looked_through_again_once_parched(self):
        for before, looks in (("Very thirsty", True), ("Dehydrated", False)):
            p = pilot(Game(hunger="", thirst="Dehydrated"))
            p.notes.at_base = lambda: True
            p.body.bandages = lambda n: None
            p.mind.handback = lambda *a, **k: ("go", "")
            p.notes.trips.update(dry_house=p.sky.hours(p.game.state()) - 1, dry_when=before)
            asked = []
            p.kitchen.consume = lambda drink: asked.append(drink)
            p.body.meet_needs()
            self.assertEqual(looks, bool(asked), before)


class Rich(unittest.TestCase):
    """Berries by the quarter litre filled the stomach on 188 kcal a day, with pounds of nuts next to them."""
    MENU = [
        "| Food                                               CALORIES     QUENCH     JOY/MAX    HEALTH    SHELF LIFE    VOLUME    SATIETY    CONSUME TIME    FRESHNESS |",
        "| 2▶8 handfuls of huckleberries (old)                     +84         +2        / +2                  2 days     0.25L      ||\\..      50 seconds              |",
        "|   1.98lbs of roasted hickory nuts (fresh)              +194         -5      +1/  =                1 season     0.07L      |||..      12 seconds              |"]

    def first(self, *days):
        game = Game(hunger="", thirst="", morale=10)
        p, took = pilot(game), []
        p.notes.trips["kcal"] = dict(zip("12", days))
        ask = p.game.ask
        opened = []

        def real(line, *a, **k):
            if line == "act eat":
                opened.append(line)
                return {"category": "INVENTORY", "text": self.MENU}
            self.assertFalse(opened and not took and line == "state", "the eating menu is open: nothing else can be asked")
            return ask(line, *a, **k)
        p.game.ask = real
        p.game.choose = lambda name, r, take=False: took.append(name) or False
        p.kitchen.consume(False)
        return took[0]

    def test_who_ate_little_takes_what_feeds(self):
        self.assertIn("nuts", self.first(188, 1585))

    def test_else_what_spoils_goes_first(self):
        self.assertIn("huckleberries", self.first(2600, 2600))


class Rations(unittest.TestCase):
    """Aug 5: in the den, a dozen steps from the stores, with army rations in his pack."""
    MENU = [
        "| Food                                        CALORIES    QUENCH    JOY/MAX    HEALTH    SHELF LIFE    VOLUME    SATIETY    CONSUME TIME    FRESHNESS |",
        "| ▶3.11lbs of acorns                               +85        -5     -20/  =                2 seasons     0.07L      ||\\..      12 seconds              |",
        "|   wheat snack bread (fresh)                     +280                  / +2                 12 weeks     0.13L      ||||.      25 seconds              |",
        "|   chocolate pudding (fresh) (cold)              +300                +2/ +4                   3 days     0.13L      |||\\.      25 seconds    sealed    |",
        "|   frankfurters & beans entree (fresh)           +254                -6/  =                   3 days     0.25L      |||\\.      50 seconds    sealed    |",
        "|   zapplesauce (fresh)                           +220                +5/  =                   3 days     0.25L      |||\\.      50 seconds    sealed    |"]

    def test_what_he_carries_counts_where_he_is_shut_in(self):
        p = pilot(Game(hunger="Famished", thirst=""))
        p.notes.base_file.write_text("[105, 105, 0]")
        p.notes.trips["portions"] = 0
        ask = p.game.ask
        p.game.ask = lambda line, *a, **k: {"category": "INVENTORY", "text": self.MENU} if line == "act eat" else ask(line, *a, **k)
        p.water.water_left = lambda: 9
        p.body.treat = lambda *_a: None
        recovering, = p.machine.made([Recovering()])
        self.assertEqual(0, p.kitchen.food_left())
        self.assertIsNone(recovering.count(p.machine.now()))


class Roots(unittest.TestCase):
    """27 cattail roots lay at home, three days of food, and the day question said two portions: raw they are bitter."""

    def setUp(self):
        self.p = pilot(Game(hunger="", thirst=""))
        here = self.p.game.state()["pos"]
        self.p.notes.base_tile = lambda: here
        self.p.kitchen.pantry = lambda: ([("27 cattail rhizomes (fresh)", 334, 0, -5, False),
                                          ("3 dandelion greens (fresh)", 40, 0, -6, False)], 0, {})

    def test_raw_roots_count_as_food(self):
        self.assertEqual(23, self.p.kitchen.food_left())
        self.assertEqual(22, self.p.notes.trips["unroasted"])

    def test_they_are_roasted_twenty_at_a_time(self):
        kitchen, did = self.p.kitchen, []
        kitchen.at_hand = lambda raw: 27 if "rhizome" in raw else 0
        kitchen.roast = lambda _tile, dish: did.append(dish) or True
        self.p.gear.arm = lambda *_a: None
        kitchen.cook_on("@1,1")
        self.assertEqual(["20 roasted cattail rhizome", "7 roasted cattail rhizome"], did)

    def test_the_pot_is_emptied_for_the_food_that_boils(self):
        """The last clean water had gone into the only pot, and 30 eggs were carried home raw."""
        kitchen, did, full = self.p.kitchen, [], [True]
        kitchen.at_hand = lambda raw: 27 if "rhizome" in raw else 0

        def roast(_tile, dish):
            if full[0]:
                raise Stop("these tools are missing: 1 tool with boiling of 1 or more.")
            return did.append(dish) or True

        self.p.water.free_pot = lambda: full.__setitem__(0, False) or True
        kitchen.roast = roast
        kitchen.bring_pot = self.p.gear.arm = lambda *_a: None
        kitchen.cook_on("@1,1")
        self.assertEqual(["20 roasted cattail rhizome", "7 roasted cattail rhizome"], did)


class Behind(unittest.TestCase):
    """After a day of 3633 kcal the next one ended at 92: only whole days were counted."""

    def lean(self, hour, today, same_day=True, yesterday=3633):
        game = Game(hunger="", thirst="")
        game.minutes = hour * 60
        p = pilot(game)
        p.notes.trips["kcal"] = {"1": 1585, "2": 3633}
        p.kitchen.diet = {"date": p.game.state()["date"] if same_day else "before", "today": today, "yesterday": yesterday}
        return p.body.ate_little(p.game.state())

    def test_little_by_the_afternoon_counts(self):
        self.assertTrue(self.lean(14, 92))
        self.assertTrue(self.lean(20, 900))

    def test_not_in_the_morning_nor_when_fed(self):
        self.assertFalse(self.lean(8, 0))
        self.assertFalse(self.lean(14, 1300))
        self.assertFalse(self.lean(20, 2300))

    def test_a_poor_day_counts_from_midnight_on(self):
        self.assertTrue(self.lean(1, 0, yesterday=527))

    def test_what_another_day_s_menu_said_does_not(self):
        self.assertFalse(self.lean(14, 92, same_day=False))


class FirstDay(unittest.TestCase):
    """A survivor of half an hour was asked about the 0 kcal of a yesterday they never had."""

    def test_no_yesterday(self):
        p = pilot(Game())
        p.kitchen.pantry = lambda: None
        p.kitchen.diet = {"yesterday": 0}
        p.notes.trips.pop("kcal", None)
        self.assertNotIn("food", p.body.ailments(p.game.state()))
        p.notes.trips["since"] -= 1
        self.assertIn("food", p.body.ailments(p.game.state()))


class Choice(unittest.TestCase):
    def menu(self, *found, hunger="Famished", thirst="Thirsty"):
        game = Game(hunger=hunger, thirst=thirst, morale=10)
        p = pilot(game)
        p.kitchen.pantry = lambda: (list(found), 0, {"category": "INVENTORY"})
        self.took = []
        p.game.choose = lambda name, r, take=False: self.took.append(name) or False
        return p.kitchen

    def test_bitter_acorns_come_last(self):
        acorns, nuts = ("18lbs of acorns", 85, -5, -20, False), ("28 handfuls of ground nuts", 21, 0, 0, False)
        self.menu(acorns, nuts).consume(False)
        self.assertEqual(["nuts" in t for t in self.took], [True, False])
        self.menu(acorns).consume(False)
        self.assertIn("acorns", self.took[0])

    def test_the_starving_go_on_with_acorns_when_only_peckish(self):
        """Underweight, 376 kcal the day before, 16 pounds of acorns at his feet: the first bite made "Peckish" of
        "Famished" and the meal was over."""
        acorns = ("16.4lbs of acorns", 85, -5, -20, False)
        for feeling, little, eaten in (("Underweight", True, 1), ("Underweight", False, 0), ("Normal", True, 0)):
            k = self.menu(acorns, hunger="Peckish")
            k.game.state = lambda now={**k.game.state(), "weight_feeling": feeling}: now
            k.body.ate_little = lambda s, little=little: little
            k.consume(False)
            self.assertEqual(len(self.took), eaten, (feeling, little))
        for morale, hunger, eaten in ((-30, "Satisfied", 0), (-30, "Hungry", 1), (-10, "Satisfied", 1)):
            k = self.menu(acorns, hunger=hunger)
            k.game.state = lambda now={**k.game.state(), "morale": morale, "weight_feeling": "Underweight"}: now
            k.body.ate_little = lambda s: True
            k.consume(False)
            self.assertEqual(len(self.took), eaten, (morale, hunger))

    def test_what_is_weighed_is_the_food_and_not_the_paper_round_it(self):
        """Seven pieces of hard cheese in a paper wrapper, 945 kcal, were counted as 115: "only 0 portions of food left"."""
        told = "paper wrapper\nCategory: Containers\nWeight: 0.61 lbs"
        k = self.menu()
        k.game.ask = lambda command: told
        self.assertAlmostEqual(k.tally([("0.52lbs hard cheese", 135, 0, 0, False)], {})[0] / 945, 1, delta=.05)
        self.assertEqual(k.per_pound("stew nobody knows", 200), 1600)  # the wrapper's weight is not remembered as the food's
        told = "stew\nWeight: 0.50 lbs"
        self.assertEqual(k.per_pound("stew nobody knows", 200), 400)
        self.assertEqual(k.per_pound("stew nobody knows", 200), 400)

    def test_raw_water_is_still_drunk_when_there_is_no_other(self):
        self.menu(("water (10L)", 0, 50, 0, False)).consume(True)
        self.assertIn("water", self.took[0])

    def test_raw_eggs_when_dried_out_with_nothing_to_drink(self):
        eggs, acorns = ("7 skink eggs", 3, 4, -8, True), ("18lbs of acorns", 85, -5, -20, False)
        k = self.menu(acorns, eggs)
        self.assertIsNone(k.consume(True))
        self.assertEqual(self.took, [])  # merely thirsty: the eggs are for cooking
        k = self.menu(acorns, eggs, hunger="Peckish", thirst="Dehydrated")
        k.consume(True)
        k.consume(False)
        self.assertEqual(["eggs" in t for t in self.took], [True])  # and no acorns on top of it
        self.menu(eggs, ("water (1L)", 0, 50, 0, False), thirst="Dehydrated").consume(True)
        self.assertIn("water", self.took[0])

    def test_what_the_game_warns_of_does_not_end_the_meal(self):
        k = self.menu(("honeydew", 67, 4, 2, False), ("2 chicory roots", 32, 0, -8, True), ("28 handfuls of ground nuts", 21, 0, -3, True))
        k.game.choose = lambda name, r, take=False: self.took.append(name) or True
        k.game.state = lambda now={**k.game.state()}: now
        k.game.ask = lambda line: {"ok": True, "category": "INVENTORY"}

        def eat(line, other="stop"):
            if "honeydew" in self.took[-1]:
                return False
            k.game.messages.append("You eat your food.")
            return True
        k.work.activity = eat
        self.assertIn("nuts", k.consume(False))

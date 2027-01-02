"""Time of day, light and season."""
import re
from datetime import datetime

from .part import Part


class Sky(Part):
    """Time of day, light and season."""

    # What the sky tells without a watch: from and to, in hours of the day.
    SKY = {"Around midnight": (23, 25), "Dead of night": (1, 4), "Around dawn": (4.5, 7), "Early morning": (5, 8),
           "Morning": (8, 11), "Around noon": (11, 13), "Afternoon": (13, 17), "Early evening": (17, 19),
           "Evening": (19, 21), "Around dusk": (18.5, 22)}
    BEFORE_TRIP = 16.4  # from this hour on the trip at dusk goes before sleep

    HOURS = "auto"  # when to go out: day, dusk or night, or whatever the lamp allows

    def start(self):
        self.dose_file = self.notes.state_dir / "last_dose"

    def hours(self, s):
        """The game's clock, in hours. Without a watch it is the last time known for sure, or else the morning it all
        began, and what has gone by since, put right by the sky."""
        day = datetime.strptime(f"{s['date'].split(', ')[-1][:3]} {s['date'].split()[-1]} 2000", "%b %d %Y").timestamp() / 3600
        gone = s.get("since_start", 0) / 3600
        try:
            at = datetime.strptime(s["time"].replace(" ", ""), "%I:%M:%S%p")
            now = day + at.hour + at.minute / 60 + at.second / 3600
        except ValueError:
            now = self.notes.trips.get("clock", day - (gone + 8) // 24 * 24 + 8) + gone
            low, high = self.SKY.get(s["time"], (0, 24))
            if s["time"] == "Around midnight" and now < day + 12:  # the new day has begun
                low, high = 0, 1
            now = min(max(now, day + low), day + high, day + 23.99)
        if "since_start" in s:
            self.notes.trips["clock"] = now - gone
        return now

    def dose_due(self, s):
        """One painkiller lasts five hours, more at once is an overdose."""
        try:
            return not 0 <= self.hours(s) - float(self.dose_file.read_text()) < 5
        except (OSError, ValueError):
            return True

    def dark(self, s, margin=0.0):
        """Trips are for the night: most of them see 40 m by day and 3 m in the dark."""
        return not 4 - margin <= self.clock(s) < 21.5

    def seen_from(self, s):
        """How far enemies see, in words."""
        if self.dark(s):
            return "dark: most enemies see only 3 tiles far"
        if re.search("fog|mist", str(s.get("weather")), re.I):
            return "daylight with fog: enemies see less far in the open than the 40 tiles of a clear day"
        return "daylight: enemies see 40 tiles far in the open"

    def out_hours(self, s, margin=0.0):
        """Whether it is the time for trips, by day or by night as it is set for this character (`auto hours day`).
        By day there is light enough to see what comes and to get home; by night most of them see little."""
        if self.when() == "day":
            return 5 - margin <= self.clock(s) <= 17
        if self.dusk():
            return 18.5 <= self.clock(s) <= 20 or 4.5 <= self.clock(s) <= 6  # or the first light, with the whole day to heal after it
        return self.dark(s, margin)

    def when(self):
        """The time for trips: day, dusk or night."""
        return self.HOURS if self.HOURS != "auto" else "dusk" if self.notes.trips.get("no_lamp") else "night"

    def dusk(self):
        """Without a lamp nothing is found in a dark house: then the last light is for the search, the dark for the way home."""
        return self.when() == "dusk"

    def clock(self, s):
        at = datetime.fromtimestamp(self.hours(s) * 3600)
        return at.hour + at.minute / 60

    @staticmethod
    def clock_text(s):
        return f"{s['date'].split(', ')[-1]} {s['time']}"

#!/usr/bin/env python3
"""Rate every monster against a plain zombie, from the game's own data, into danger.json.

What counts: how much it hurts a turn, how long it lasts against a mace, how fast it is.
Run it again after an update of the game."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARMOR, BLOW = 8, 24  # what the clothes take off a hit, what a hit with a mace does


def load():
    found = {}
    for file in sorted((HERE.parent.parent / "data/json/monsters").rglob("*.json")):
        for m in json.loads(file.read_text()):
            if m.get("type") == "MONSTER":
                found[m.get("id") or m.get("abstract")] = m
    return found


def value(all_of_them, m, key, depth=0):
    if key in m:
        return m[key]
    parent = all_of_them.get(m.get("copy-from"))
    if parent is None or parent is m or depth > 12:
        return None
    v = value(all_of_them, parent, key, depth + 1)
    if isinstance(v, (int, float)):
        v = v * m.get("proportional", {}).get(key, 1) + m.get("relative", {}).get(key, 0)
    return v


def score(get):
    speed = (get("speed") or 100) / 100
    hurt = (get("melee_dice") or 0) * ((get("melee_dice_sides") or 0) + 1) / 2 - ARMOR * .6
    hurt += sum(d.get("amount", 0) for d in get("melee_damage") or [] if isinstance(d, dict))
    for special in get("special_attacks") or []:
        if isinstance(special, dict) and special.get("damage_max_instance"):
            every = special.get("cooldown", 5)
            hurt += sum(d.get("amount", 0) for d in special["damage_max_instance"]) * .6 / \
                max(1, every if isinstance(every, (int, float)) else 5)
    hits = min(.95, .3 + .06 * (get("melee_skill") or 0))
    blow = max(2, BLOW - (get("armor") or {}).get("bash", 0)) * max(.3, .85 - .06 * (get("dodge") or 0))
    return max(1, hurt) * hits * speed * max(1, speed) ** 1.5 * (get("hp") or 1) / blow


def main():
    them, rated = load(), {}
    plain = score(lambda key: value(them, them["mon_zombie"], key))
    for m in them.values():
        name = value(them, m, "name")
        name = name.get("str", name.get("str_sp")) if isinstance(name, dict) else name
        if name and "abstract" not in m:
            rate = round((score(lambda key: value(them, m, key)) / plain) ** .75, 1)
            rated[name] = max(rate, rated.get(name, 0))
    (HERE / "danger.json").write_text(json.dumps(dict(sorted(rated.items())), indent=0) + "\n")
    print(f"{len(rated)} rated")


if __name__ == "__main__":
    main()

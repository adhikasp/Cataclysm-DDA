"""Every part is there, and nobody calls what no part has: an attribute mistyped shows up only when he needs it."""
import ast
import collections
import unittest
from pathlib import Path

import pilot as package
from pilot.pilot import PARTS

from .fake import Game, pilot

HERE = Path(package.__file__).parent


def names(target):
    return {n.id for n in ast.walk(target) if isinstance(n, ast.Name)}


class Wiring(unittest.TestCase):
    def test_every_name_is_known(self):
        have, used = {}, collections.defaultdict(set)
        for part in (*PARTS, "pilot"):
            tree = ast.parse((HERE / f"{part}.py").read_text())
            own = have.setdefault(part, {"start", "unwound", "name"})
            for c in tree.body:
                if not isinstance(c, ast.ClassDef):
                    continue
                for n in c.body:
                    if isinstance(n, ast.FunctionDef):
                        own.add(n.name)
                    elif isinstance(n, ast.Assign):
                        own |= {name for t in n.targets for name in names(t)}
                    elif isinstance(n, ast.AnnAssign):
                        own |= names(n.target)
            for n in ast.walk(tree):
                if not isinstance(n, ast.Attribute):
                    continue
                v = n.value
                if isinstance(v, ast.Name) and v.id in ("self", "me") and n.attr not in PARTS:
                    of = part
                elif isinstance(v, ast.Attribute) and v.attr in PARTS and isinstance(v.value, ast.Name) and v.value.id in ("self", "me"):
                    of = v.attr
                else:
                    continue
                if isinstance(n.ctx, ast.Store):
                    have.setdefault(of, {"start", "unwound", "name"}).add(n.attr)
                else:
                    used[of].add((n.attr, f"{part}.py:{n.lineno}"))
        missing = {f"{of}.{name}": where for of, lot in used.items() for name, where in lot if name not in have[of] and name != "parts" and of != "pilot"}
        self.assertEqual({}, missing)

    def test_skills(self):
        p = pilot(Game())
        for name in ("campaign", "trip", "loot", "fight", "needs", "sleep", "home", "wait", "places"):
            self.assertIn(name, p.skills)
        self.assertIn("there is no skill dance. There are:", p.run(["dance"])[0][0])

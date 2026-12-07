#!/usr/bin/env python3
"""Check the AG-EQA example episode against its schema, scene and maps.

Usage:  python3 scripts/validate.py [path/to/episodes.jsonl]

With no argument it checks episodes/example.jsonl (the hand-made example).
For another file, the scene and maps are looked up next to it: for
real/episodes/town03.jsonl they are real/scenes/ and real/maps/.

Prints PASS or FAIL for each of the 8 rules and exits with code 0 only if
all of them pass. Needs only the standard library; if the `jsonschema`
package is installed it is used for rule 1, otherwise a small built-in
checker is used.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 2048


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def mini_validate(value, schema, path="$"):
    """Tiny JSON Schema checker: only the keywords episode.schema.json uses."""
    types = {"object": dict, "array": list, "string": str, "boolean": bool,
             "integer": int, "number": (int, float)}
    kind = schema.get("type")
    if kind:
        ok = isinstance(value, types[kind])
        if kind in ("integer", "number") and isinstance(value, bool):
            ok = False
        if not ok:
            return ["%s: expected %s" % (path, kind)]
    errors = []
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: %r is not one of %s" % (path, value, schema["enum"]))
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append("%s: %r does not match %s" % (path, value, schema["pattern"]))
        if len(value) < schema.get("minLength", 0):
            errors.append("%s: string is too short" % path)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append("%s: %s is below %s" % (path, value, schema["minimum"]))
        if "maximum" in schema and value > schema["maximum"]:
            errors.append("%s: %s is above %s" % (path, value, schema["maximum"]))
        if "multipleOf" in schema and value % schema["multipleOf"] != 0:
            errors.append("%s: %s is not a multiple of %s" % (path, value, schema["multipleOf"]))
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append("%s: too few items" % path)
        if len(value) > schema.get("maxItems", len(value)):
            errors.append("%s: too many items" % path)
        if schema.get("uniqueItems") and any(v in value[:n] for n, v in enumerate(value)):
            errors.append("%s: items are not unique" % path)
        if "items" in schema:
            for n, item in enumerate(value):
                errors += mini_validate(item, schema["items"], "%s[%d]" % (path, n))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append("%s: missing field %r" % (path, key))
        for key, item in value.items():
            if key in props:
                errors += mini_validate(item, props[key], "%s.%s" % (path, key))
            elif schema.get("additionalProperties") is False:
                errors.append("%s: unknown field %r" % (path, key))
    return errors


def schema_errors(episode, schema):
    try:
        import jsonschema
    except ImportError:
        return mini_validate(episode, schema), "built-in checker"
    validator = jsonschema.Draft202012Validator(schema)
    errors = ["%s: %s" % ("/".join(map(str, e.path)) or "$", e.message)
              for e in validator.iter_errors(episode)]
    return errors, "jsonschema"


def main():
    episodes_path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "episodes" / "example.jsonl"
    data = episodes_path.parent.parent     # the folder that holds episodes/, scenes/ and maps/
    ctx = {}  # things loaded by one rule and reused by later rules

    def rule_1():
        raw = episodes_path.read_bytes()
        ctx["size"] = len(raw)
        lines = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip()]
        if len(lines) != 1:
            return False, "expected exactly 1 line, found %d" % len(lines)
        episode = json.loads(lines[0])
        errors, engine = schema_errors(episode, load_json(ROOT / "schema" / "episode.schema.json"))
        if errors:
            return False, "; ".join(errors)
        ctx["ep"] = episode
        return True, "1 line, matches the schema (%s)" % engine

    def rule_2():
        ep = ctx["ep"]
        ok = isinstance(ep["answer"], int) and 0 <= ep["answer"] < len(ep["options"])
        return ok, "answer %r -> %r" % (ep["answer"], ep["options"][ep["answer"]] if ok else None)

    def rule_3():
        ep = ctx["ep"]
        town = ep["episode_id"].split("_")[0]
        grid = load_json(data / "maps" / town / "uav_grid.json")
        cell = ep["start"]["uav"]["cell"]
        if not all(0 <= c < n for c, n in zip(cell, grid["size"])):
            return False, "cell %s is outside the %s grid" % (cell, grid["size"])
        if cell in grid["blocked"]:
            return False, "cell %s is blocked (inside a building)" % cell
        height = grid["floor_m"] + grid["level_step_m"] * cell[2]
        floor = ep["limits"]["uav_floor_m"]
        if height < floor:
            return False, "cell %s is at %s m, below the %s m floor" % (cell, height, floor)
        x, y = grid["spacing_m"] * cell[0], grid["spacing_m"] * cell[1]
        return True, "cell %s = (%s, %s) m at %s m high, free, floor %s m" % (cell, x, y, height, floor)

    def rule_4():
        ep = ctx["ep"]
        town = ep["episode_id"].split("_")[0]
        graph = load_json(data / "maps" / town / "road_graph.json")
        node = ep["start"]["ugv"]["node"]
        found = [n for n in graph["nodes"] if n["id"] == node]
        if not found:
            return False, "node %s is not in the road graph" % node
        return True, "node %s = (%s, %s) m" % (node, found[0]["x"], found[0]["y"])

    def rule_5():
        ep = ctx["ep"]
        scene = load_json(data / "scenes" / (ep["scene_id"] + ".json"))
        zones = {o["object_id"]: o["zone"] for o in scene["objects"]}
        problems = []
        for item in ep["evidence"]:
            oid = item["object_id"]
            if oid not in zones:
                problems.append("%s is not in the scene" % oid)
            elif zones[oid] != item["zone"]:
                problems.append("%s: zone %r here but %r in the scene" % (oid, item["zone"], zones[oid]))
        if problems:
            return False, "; ".join(problems)
        return True, "%d evidence objects found with matching zones" % len(ep["evidence"])

    def rule_6():
        seen = [sorted(item["visible_to"]) for item in ctx["ep"]["evidence"]]
        uav_only, ugv_only = seen.count(["uav"]), seen.count(["ugv"])
        return uav_only >= 1 and ugv_only >= 1, "%d drone-only, %d ground-only" % (uav_only, ugv_only)

    def rule_7():
        ep = ctx["ep"]
        seen = [item["visible_to"] for item in ep["evidence"]]
        expected = {
            "uav_alone": all("uav" in s for s in seen),    # drone sees every item
            "ugv_alone": all("ugv" in s for s in seen),    # ground robot sees every item
            "blind_guess": False,                          # must be false for a kept question
            "team_oracle": all(len(s) > 0 for s in seen),  # every item is seen by someone
        }
        wrong = ["%s is %s, expected %s" % (k, ep["certificate"][k], v)
                 for k, v in expected.items() if ep["certificate"][k] != v]
        if wrong:
            return False, "; ".join(wrong)
        return True, "uav_alone, ugv_alone, team_oracle follow from visible_to; blind_guess is false"

    def rule_8():
        return ctx["size"] < MAX_BYTES, "%d bytes (limit %d)" % (ctx["size"], MAX_BYTES)

    rules = [
        ("line parses and matches the schema", rule_1),
        ("answer is a valid index", rule_2),
        ("drone start cell is legal", rule_3),
        ("ground robot start node exists", rule_4),
        ("evidence objects match the scene", rule_5),
        ("evidence is split between robots", rule_6),
        ("certificate agrees with evidence", rule_7),
        ("example file is under 2 KB", rule_8),
    ]
    passed = 0
    for number, (title, rule) in enumerate(rules, start=1):
        try:
            ok, detail = rule()
        except KeyError as err:
            ok, detail = False, "could not run: missing %s (an earlier rule failed?)" % err
        except (OSError, ValueError) as err:
            ok, detail = False, "could not run: %s" % err
        passed += ok
        print("%s  %d. %-36s %s" % ("PASS" if ok else "FAIL", number, title, detail))
    print("\n%d/%d rules passed" % (passed, len(rules)))
    return 0 if passed == len(rules) else 1


if __name__ == "__main__":
    sys.exit(main())

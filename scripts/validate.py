#!/usr/bin/env python3
"""Check AG-EQA episodes against the schema, the scene, the maps and the run.

Usage:  python3 scripts/validate.py [path/to/episodes.jsonl]

With no argument it checks episodes/example.jsonl (the hand-made example).
For another file, the other files are looked up next to it: for
real/episodes/town03.jsonl they are real/scenes/, real/maps/, real/runs/ and
real/certificates/. The file may hold any number of episodes, one per line.

Prints PASS, FAIL or SKIP for each of the 10 rules of every episode and exits
with code 0 only if no rule fails. SKIP means the file a rule needs does not
exist (for example, a hand-made episode has no measured certificate).
Needs only the standard library; if the `jsonschema` package is installed it
is used for rule 1, otherwise a small built-in checker is used.
"""
import heapq
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 2048


class Skip(Exception):
    pass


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
        first = schema.get("prefixItems", [])
        for n, item in enumerate(value):
            if n < len(first):
                errors += mini_validate(item, first[n], "%s[%d]" % (path, n))
            elif isinstance(schema.get("items"), dict):
                errors += mini_validate(item, schema["items"], "%s[%d]" % (path, n))
            elif schema.get("items") is False:
                errors.append("%s: too many items" % path)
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


def road_distance(graph, a, b):
    """Shortest distance along the road graph between two road points."""
    pos = {n["id"]: (n["x"], n["y"], n.get("z", 0.0)) for n in graph["nodes"]}
    near = {n: [] for n in pos}
    for u, v in graph["edges"]:
        d = math.dist(pos[u], pos[v])
        near[u].append((v, d))
        near[v].append((u, d))
    best, heap = {a: 0.0}, [(0.0, a)]
    while heap:
        d, u = heapq.heappop(heap)
        if u == b:
            return d
        if d > best[u]:
            continue
        for v, w in near[u]:
            if d + w < best.get(v, 1e18):
                best[v] = d + w
                heapq.heappush(heap, (d + w, v))
    raise ValueError("road point %s cannot be reached from %s" % (b, a))


def check_episode(line, data, schema):
    """Run the 10 rules on one line. Returns a list of (status, title, detail)."""
    ctx = {}  # things loaded by one rule and reused by later rules

    def maps(name):
        return load_json(data / "maps" / ctx["ep"]["episode_id"].split("_")[0] / name)

    def rule_1():
        episode = json.loads(line)
        errors, engine = schema_errors(episode, schema)
        if errors:
            return False, "; ".join(errors)
        ctx["ep"] = episode
        return True, "valid JSON, matches the schema (%s)" % engine

    def rule_2():
        ep = ctx["ep"]
        ok = isinstance(ep["answer"], int) and 0 <= ep["answer"] < len(ep["options"])
        return ok, "answer %r -> %r" % (ep["answer"], ep["options"][ep["answer"]] if ok else None)

    def rule_3():
        ep, grid = ctx["ep"], maps("uav_grid.json")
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
        node = ctx["ep"]["start"]["ugv"]["node"]
        found = [n for n in maps("road_graph.json")["nodes"] if n["id"] == node]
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
        size = len(line.encode("utf-8")) + 1
        return size < MAX_BYTES, "%d bytes (limit %d)" % (size, MAX_BYTES)

    def rule_9():
        ep = ctx["ep"]
        path = data / "runs" / (ep["episode_id"] + "_oracle.jsonl")
        if not path.exists():
            raise Skip("no run file %s" % path.name)
        run = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        grid, graph = maps("uav_grid.json"), maps("road_graph.json")
        node, metres = ep["start"]["ugv"]["node"], 0.0
        for step in run:
            act = step["uav"]
            if act["type"] == "MOVE":
                metres += grid["spacing_m"] * act["cells"] * (math.sqrt(2) if len(act["dir"]) == 2 else 1)
            elif act["type"] == "HEIGHT":
                metres += grid["level_step_m"] * abs(act["levels"])
            act = step["ugv"]
            if act["type"] == "MOVE":
                metres += road_distance(graph, node, act["node"])
                node = act["node"]
        last = run[-1]
        answers = [a for a in (last["uav"], last["ugv"]) if a["type"] == "ANSWER"]
        ref = ep["reference"]
        problems = []
        if not answers or answers[0]["option"] != ep["answer"]:
            problems.append("the run does not end with the correct answer")
        if len(run) != ref["oracle_rounds"]:
            problems.append("run has %d rounds, reference says %d" % (len(run), ref["oracle_rounds"]))
        if abs(metres - ref["oracle_path_m"]) > 1.0:
            problems.append("run travels %.1f m, reference says %s" % (metres, ref["oracle_path_m"]))
        if problems:
            return False, "; ".join(problems)
        return True, "run file gives %d rounds and %.1f m, as in reference" % (len(run), metres)

    def rule_10():
        ep = ctx["ep"]
        path = data / "certificates" / (ep["episode_id"] + ".json")
        if not path.exists():
            raise Skip("no measured certificate %s" % path.name)
        measured = load_json(path)["objects"]
        problems = []
        for item in ep["evidence"]:
            m = measured[item["object_id"]]
            expected = (["uav"] if m["drone_cells_seeing_it"] > 0 else []) + (["ugv"] if m["road_points_seeing_it"] > 0 else [])
            if sorted(item["visible_to"]) != expected:
                problems.append("%s: visible_to is %s, measurements give %s" % (item["object_id"], item["visible_to"], expected))
        if problems:
            return False, "; ".join(problems)
        return True, "visible_to equals the measured counts for %d objects" % len(ep["evidence"])

    rules = [
        ("line parses and matches the schema", rule_1),
        ("answer is a valid index", rule_2),
        ("drone start cell is legal", rule_3),
        ("ground robot start node exists", rule_4),
        ("evidence objects match the scene", rule_5),
        ("evidence is split between robots", rule_6),
        ("certificate agrees with evidence", rule_7),
        ("episode line is under 2 KB", rule_8),
        ("reference matches the run file", rule_9),
        ("visible_to matches measurements", rule_10),
    ]
    results = []
    for title, rule in rules:
        try:
            ok, detail = rule()
            status = "PASS" if ok else "FAIL"
        except Skip as why:
            status, detail = "SKIP", str(why)
        except KeyError as err:
            status, detail = "FAIL", "could not run: missing %s (an earlier rule failed?)" % err
        except (OSError, ValueError) as err:
            status, detail = "FAIL", "could not run: %s" % err
        results.append((status, title, detail))
    return ctx.get("ep", {}).get("episode_id", "?"), results


def main():
    episodes_path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "episodes" / "example.jsonl"
    data = episodes_path.parent.parent     # the folder that holds episodes/, scenes/, maps/, ...
    try:
        lines = [ln for ln in episodes_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        schema = load_json(ROOT / "schema" / "episode.schema.json")
    except (OSError, ValueError) as err:
        print("FAIL  could not read the input: %s" % err)
        return 1
    if not lines:
        print("FAIL  %s holds no episodes" % episodes_path)
        return 1
    totals = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    for line in lines:
        episode_id, results = check_episode(line, data, schema)
        if len(lines) > 1:
            print("== %s" % episode_id)
        for number, (status, title, detail) in enumerate(results, start=1):
            totals[status] += 1
            print("%s %2d. %-34s %s" % (status, number, title, detail))
    print("\n%d episode%s: %d passed, %d failed, %d skipped" % (
        len(lines), "" if len(lines) == 1 else "s", totals["PASS"], totals["FAIL"], totals["SKIP"]))
    return 0 if totals["FAIL"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

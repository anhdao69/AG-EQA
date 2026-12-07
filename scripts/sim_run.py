#!/usr/bin/env python3
"""Find the shortest possible run of the real episode, then play and record it.

Usage:  python scripts/sim_run.py            (after sim_build.py)

Step 1, measure.  Every position and camera direction from which a robot might
    see its evidence object is rendered with the robot's real camera
    (1280 x 720, 90 degrees). The object is "seen" if it covers at least
    SEEN_PIXELS pixels.
Step 2, search.  An exhaustive search over each robot's legal actions finds
    the fewest rounds in which a team can answer, and among those the least
    distance travelled. Both ways of sharing are tried: the drone tells the
    ground robot, or the ground robot tells the drone.
Step 3, play.  The plan is played round by round. Both camera images are saved
    and every claim of "sees" is measured again in the picture.

The rules used (see the README for where the proposal leaves them open):
  drone         one action per round: fly 1 or 2 cells in one of 8 directions,
                go up or down one level, turn 45 degrees, or tilt the camera
                (nadir = straight down, oblique = level with the horizon)
  ground robot  one action per round: drive at most 30 m along the road, or
                turn its camera 45 degrees
  messages      read by the other robot at the start of the next round
  answer        given by a robot that sees its object and has got the message

Writes  real/runs/<episode_id>/r<NN>_uav.jpg, r<NN>_ugv.jpg, block_top.jpg
        real/runs/<episode_id>/states.json     what happened each round
        real/runs/<episode_id>/views.json      every state that sees its object
        real/runs/<episode_id>_oracle.jsonl    the actions, one round per line
and fills "reference" in real/episodes/town03.jsonl.
"""
import heapq
import json
import math
import sys
import time

import carla
from PIL import Image

from sim_lib import (FOV, REAL, UGV_EYE_M, Cameras, Frame, Sync, connect, instance_keys,
                     load_json, object_pixels, save_json, spawn_scene)

SIZE = (1280, 720)
SEEN_PIXELS = 150            # an object counts as seen when it covers this many pixels
MAX_RANGE_M = 140            # beyond this a car is smaller than SEEN_PIXELS; not rendered
MAX_ACTIONS = 14
BATCH = 8
DIRS = {(1, 0): "E", (1, 1): "NE", (0, 1): "N", (-1, 1): "NW", (-1, 0): "W", (-1, -1): "SW", (0, -1): "S", (1, -1): "SE"}
PITCH = {"nadir": -90.0, "oblique": 0.0}


def turn_off(a, b):
    """Smallest angle between two directions, in degrees."""
    return abs((a - b + 180) % 360 - 180)


class World:
    """The maps of one episode, with the legal actions of both robots."""

    def __init__(self, ep, grid, graph, frame):
        self.ep, self.grid, self.frame = ep, grid, frame
        self.blocked = {tuple(c) for c in grid["blocked"]}
        self.size = grid["size"]
        self.pos = {n["id"]: (n["x"], n["y"], n["z"]) for n in graph["nodes"]}
        near = {n: [] for n in self.pos}
        for a, b in graph["edges"]:
            d = math.dist(self.pos[a], self.pos[b])
            near[a].append((b, d))
            near[b].append((a, d))
        self.reach = {}                      # road points within 30 m along the road
        for start in self.pos:
            best, heap = {start: 0.0}, [(0.0, start)]
            while heap:
                d, u = heapq.heappop(heap)
                if d > best[u]:
                    continue
                for v, w in near[u]:
                    if d + w <= 30.0 and d + w < best.get(v, 1e18):
                        best[v] = d + w
                        heapq.heappush(heap, (d + w, v))
            self.reach[start] = [(v, d) for v, d in best.items() if v != start]

    def cell_xyz(self, cell):
        g = self.grid
        return (g["spacing_m"] * cell[0], g["spacing_m"] * cell[1], g["floor_m"] + g["level_step_m"] * cell[2])

    def free(self, i, j, k):
        return 0 <= i < self.size[0] and 0 <= j < self.size[1] and 0 <= k < self.size[2] and (i, j, k) not in self.blocked

    def uav_actions(self, s):
        """(next state, metres, action) for every legal drone action."""
        i, j, k, yaw, gimbal = s
        out = []
        for (dx, dy), name in DIRS.items():
            for cells in (1, 2):
                if all(self.free(i + dx * n, j + dy * n, k) for n in range(1, cells + 1)):
                    metres = self.grid["spacing_m"] * cells * math.hypot(dx, dy)
                    out.append(((i + dx * cells, j + dy * cells, k, yaw, gimbal), metres, {"type": "MOVE", "dir": name, "cells": cells}))
        for dz in (1, -1):
            if self.free(i, j, k + dz):
                out.append(((i, j, k + dz, yaw, gimbal), self.grid["level_step_m"], {"type": "HEIGHT", "levels": dz}))
        for turn in (45, -45):
            out.append(((i, j, k, (yaw + turn) % 360, gimbal), 0.0, {"type": "LOOK", "yaw": (yaw + turn) % 360}))
        other = "oblique" if gimbal == "nadir" else "nadir"
        out.append(((i, j, k, yaw, other), 0.0, {"type": "LOOK", "gimbal": other}))
        return out

    def ugv_actions(self, s):
        node, yaw = s
        out = [((v, yaw), d, {"type": "MOVE", "node": v}) for v, d in self.reach[node]]
        for turn in (45, -45):
            out.append(((node, (yaw + turn) % 360), 0.0, {"type": "LOOK", "yaw": (yaw + turn) % 360}))
        return out

    def uav_pose(self, s):
        x, y, z = self.cell_xyz(s[:3])
        return carla.Transform(self.frame.loc(x, y, z), self.frame.rot(s[3], pitch=PITCH[s[4]]))

    def ugv_pose(self, s):
        x, y, z = self.pos[s[0]]
        return carla.Transform(self.frame.loc(x, y, z + UGV_EYE_M), self.frame.rot(s[1]))

    # ---- states worth rendering: the object could be inside the picture ----
    def uav_candidates(self, target):
        tx, ty, tz = target
        out = []
        for k in range(self.size[2]):
            for j in range(self.size[1]):
                for i in range(self.size[0]):
                    if not self.free(i, j, k):
                        continue
                    x, y, z = self.cell_xyz((i, j, k))
                    dx, dy, h = tx - x, ty - y, z - tz
                    flat = math.hypot(dx, dy)
                    if math.hypot(flat, h) > MAX_RANGE_M:
                        continue
                    bearing = math.degrees(math.atan2(dy, dx))
                    for yaw in range(0, 360, 45):
                        a = math.radians(yaw)
                        ahead, right = dx * math.cos(a) + dy * math.sin(a), dx * math.sin(a) - dy * math.cos(a)
                        if abs(right) <= 1.1 * h and abs(ahead) <= 1.1 * h * SIZE[1] / SIZE[0]:
                            out.append((i, j, k, yaw, "nadir"))
                        if flat > 1 and turn_off(yaw, bearing) <= 50 and math.degrees(math.atan2(h, flat)) <= 33:
                            out.append((i, j, k, yaw, "oblique"))
        return out

    def ugv_candidates(self, target):
        tx, ty, tz = target
        out = []
        for node, (x, y, z) in self.pos.items():
            if math.dist((x, y, z), target) > MAX_RANGE_M:
                continue
            bearing = math.degrees(math.atan2(ty - y, tx - x))
            out += [(node, yaw) for yaw in range(0, 360, 45) if turn_off(yaw, bearing) <= 50]
        return out


def shortest(start, actions, goals, budget):
    """Least metres to reach any goal state in exactly n actions, for n = 0..budget.

    Returns {n: (metres, [actions])} for every n in which a goal can be reached.
    """
    layer, layers, found = {start: (0.0, None, None)}, [], {}
    for n in range(budget + 1):
        layers.append(layer)
        hits = [(m, s) for s, (m, _, _) in layer.items() if s in goals]
        if hits:
            metres, state = min(hits)
            plan = []
            for back in range(n, 0, -1):
                _, prev, act = layers[back][state]
                plan.append(act)
                state = prev
            found[n] = (metres, plan[::-1])
        nxt = {}
        for s, (m, _, _) in layer.items():
            for t, cost, act in actions(s):
                if t not in nxt or m + cost < nxt[t][0]:
                    nxt[t] = (m + cost, s, act)
        layer = nxt
    return found


def best_within(found, limit):
    """The cheapest plan that uses at most `limit` actions, or None."""
    options = [(m, n, plan) for n, (m, plan) in found.items() if n <= limit]
    return min(options, key=lambda o: (o[0], o[1])) if options else None


def measure(seg, states, pose, actor, oid, keys, label):
    """Render every candidate state; return {state: pixels} for those that see the object."""
    t0, seen = time.time(), {}
    for n in range(0, len(states), BATCH):
        batch = states[n:n + BATCH]
        counts = object_pixels(seg, [pose(s) for s in batch], {oid: actor}, keys, settle=2)
        for s, row in zip(batch, counts):
            if row[oid] >= SEEN_PIXELS:
                seen[s] = row[oid]
    print("%s: %d candidate states rendered, %d see %s  (%.0f s)" % (label, len(states), len(seen), oid, time.time() - t0))
    return seen


def rgb(img):
    return Image.fromarray(img[:, :, 2::-1])


def main():
    path = REAL / "episodes" / "town03.jsonl"
    ep = json.loads(path.read_text().splitlines()[0])
    town = ep["episode_id"].split("_")[0]
    frame = Frame(load_json(REAL / "maps" / town / "frame.json"))
    scene = load_json(REAL / "scenes" / (ep["scene_id"] + ".json"))
    model = World(ep, load_json(REAL / "maps" / town / "uav_grid.json"), load_json(REAL / "maps" / town / "road_graph.json"), frame)
    objects = {o["object_id"]: o for o in scene["objects"]}
    out = REAL / "runs" / ep["episode_id"]
    out.mkdir(parents=True, exist_ok=True)
    uav_obj = next(e["object_id"] for e in ep["evidence"] if e["visible_to"] == ["uav"])
    ugv_obj = next(e["object_id"] for e in ep["evidence"] if e["visible_to"] == ["ugv"])
    target = {oid: (objects[oid]["position"][0], objects[oid]["position"][1], objects[oid]["position"][2] + 0.7) for oid in (uav_obj, ugv_obj)}
    uav = tuple(ep["start"]["uav"]["cell"]) + (ep["start"]["uav"]["yaw"], ep["start"]["uav"]["gimbal"])
    ugv = (ep["start"]["ugv"]["node"], ep["start"]["ugv"]["yaw"])

    client, world = connect("Town03")
    log, states = [], []
    with Sync(world):
        actors = spawn_scene(world, frame, scene)
        for _ in range(10):
            world.tick()
        seg = Cameras(world, "instance_segmentation", BATCH, SIZE[0], SIZE[1], FOV)
        cam = Cameras(world, "rgb", 2, SIZE[0], SIZE[1], FOV)
        try:
            keys = instance_keys(world, seg, actors, frame, scene)
            # ---- step 1: which states really see the objects ----
            uav_sees = measure(seg, model.uav_candidates(target[uav_obj]), model.uav_pose, actors[uav_obj], uav_obj, keys, "drone")
            ugv_sees = measure(seg, model.ugv_candidates(target[ugv_obj]), model.ugv_pose, actors[ugv_obj], ugv_obj, keys, "ground robot")
            save_json(out / "views.json", {
                "seen_pixels": SEEN_PIXELS,
                "uav": [{"cell": list(s[:3]), "yaw": s[3], "gimbal": s[4], "pixels": p} for s, p in sorted(uav_sees.items())],
                "ugv": [{"node": s[0], "yaw": s[1], "pixels": p} for s, p in sorted(ugv_sees.items())]})

            # ---- step 2: the shortest run ----
            uav_plans = shortest(uav, model.uav_actions, uav_sees, MAX_ACTIONS)
            ugv_plans = shortest(ugv, model.ugv_actions, ugv_sees, MAX_ACTIONS)
            choice = None
            for rounds in range(2, MAX_ACTIONS + 3):
                options = []
                for teller in ("uav", "ugv"):        # the teller sends, the other robot answers
                    tell = best_within(uav_plans if teller == "uav" else ugv_plans, rounds - 2)
                    answer = best_within(ugv_plans if teller == "uav" else uav_plans, rounds - 1)
                    if tell and answer:
                        options.append((tell[0] + answer[0], teller, tell[2], answer[2]))
                if options:
                    choice = (rounds,) + min(options, key=lambda o: (o[0], o[1]))
                    break
            if choice is None:
                print("no run of at most %d rounds exists" % (MAX_ACTIONS + 2))
                return 1
            rounds, metres, teller, tell_plan, answer_plan = choice
            plan = {teller: tell_plan, ("ugv" if teller == "uav" else "uav"): answer_plan}
            print("shortest run: %d rounds, %.1f m; the %s tells, the other answers" % (rounds, metres, "drone" if teller == "uav" else "ground robot"))

            # ---- step 3: play and record ----
            top = Cameras(world, "rgb", 1, 900, 900, FOV)
            img = top.shoot([carla.Transform(frame.loc(150, 150, 150), carla.Rotation(pitch=-90, yaw=-90))], settle=12)[0]
            rgb(img).save(out / "block_top.jpg", quality=90)
            top.destroy()
            sent_bytes, path_m, inbox, told = 0, {"uav": 0.0, "ugv": 0.0}, {"uav": False, "ugv": False}, False
            knows = {"uav": False, "ugv": False}
            for rnd in range(1, rounds + 1):
                poses = [model.uav_pose(uav), model.ugv_pose(ugv)]
                pictures = cam.shoot(poses, settle=12)
                counts = object_pixels(seg, poses, {e["object_id"]: actors[e["object_id"]] for e in ep["evidence"]}, keys)
                rgb(pictures[0]).save(out / ("r%02d_uav.jpg" % rnd), quality=90)
                rgb(pictures[1]).save(out / ("r%02d_ugv.jpg" % rnd), quality=90)
                pixels = {"uav": counts[0], "ugv": counts[1]}
                sees = {"uav": pixels["uav"][uav_obj] >= SEEN_PIXELS, "ugv": pixels["ugv"][ugv_obj] >= SEEN_PIXELS}
                got = dict(inbox)
                inbox = {"uav": False, "ugv": False}
                for robot in knows:
                    knows[robot] = knows[robot] or got[robot]
                ux, uy, uz = model.cell_xyz(uav[:3])
                state = {"round": rnd, "uav": {"cell": list(uav[:3]), "xyz": [ux, uy, uz], "yaw": uav[3], "gimbal": uav[4]},
                         "ugv": {"node": ugv[0], "xy": list(model.pos[ugv[0]][:2]), "yaw": ugv[1]}, "pixels": pixels,
                         "got_message": "uav" if got["uav"] else ("ugv" if got["ugv"] else None), "message_bytes": sent_bytes,
                         "uav_path_m": round(path_m["uav"], 1), "ugv_path_m": round(path_m["ugv"], 1)}
                acts = {}
                for robot, own, other in (("uav", uav_obj, ugv_obj), ("ugv", ugv_obj, uav_obj)):
                    step = plan[robot]
                    if rnd <= len(step):
                        acts[robot] = step[rnd - 1]
                    elif robot == teller and not told:
                        assert sees[robot], "the plan says the %s sees %s here, but the picture does not show it" % (robot, own)
                        text = "The car hidden %s at (%d, %d) is %s. Check the other car at (%d, %d)." % (
                            "from the street" if objects[own]["zone"] == "hidden_from_street" else "under cover",
                            objects[own]["position"][0], objects[own]["position"][1], objects[own]["colour"],
                            objects[other]["position"][0], objects[other]["position"][1])
                        acts[robot] = {"type": "SEND", "text": text}
                        sent_bytes += len(text.encode("utf-8"))
                        inbox["ugv" if robot == "uav" else "uav"] = told = True
                    elif robot != teller and sees[robot] and knows[robot]:
                        acts[robot] = {"type": "ANSWER", "option": ep["answer"]}
                    else:
                        acts[robot] = {"type": "WAIT"}
                # apply both actions at the same time
                for robot, current, options in (("uav", uav, model.uav_actions), ("ugv", ugv, model.ugv_actions)):
                    if acts[robot]["type"] in ("MOVE", "HEIGHT", "LOOK"):
                        nxt, cost, _ = next(o for o in options(current) if o[2] == acts[robot])
                        path_m[robot] += cost
                        if robot == "uav":
                            uav = nxt
                        else:
                            ugv = nxt
                log.append({"round": rnd, "uav": acts["uav"], "ugv": acts["ugv"]})
                states.append(dict(state, actions=acts))
                print("round %2d  uav %-40s ugv %-30s uav px %s  ugv px %s" % (
                    rnd, json.dumps(acts["uav"])[:40], json.dumps(acts["ugv"])[:30], pixels["uav"], pixels["ugv"]))
            if not any(a["type"] == "ANSWER" for a in (log[-1]["uav"], log[-1]["ugv"])):
                print("the plan ended without an answer")
                return 1
        finally:
            cam.destroy()
            seg.destroy()

    total = round(path_m["uav"] + path_m["ugv"])
    ep["reference"] = {"oracle_rounds": len(log), "oracle_path_m": total}
    path.write_text(json.dumps(ep, separators=(",", ":")) + "\n", encoding="utf-8")
    (REAL / "runs" / (ep["episode_id"] + "_oracle.jsonl")).write_text(
        "".join(json.dumps(line, separators=(",", ":")) + "\n" for line in log), encoding="utf-8")
    save_json(out / "states.json", {"episode_id": ep["episode_id"], "seen_pixels": SEEN_PIXELS, "rounds": states})
    print("answered %r in round %d; drone travelled %.0f m, ground robot drove %.0f m, %d message bytes" % (
        ep["options"][ep["answer"]], len(log), path_m["uav"], path_m["ugv"], sent_bytes))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Play and record the oracle run of the real episode in CARLA-Air.

Usage:  python scripts/sim_run.py            (after sim_build.py)

The oracle is a script that knows where the evidence is and plays by the
rules. Its run is a reference, not a proven minimum: the drone flies towards
the cell nearest its object and stops as soon as it sees it; the ground robot
takes the shortest road route to the nearest road point that sees its object.

  drone         1 or 2 grid cells per round in one of 8 directions
  ground robot  at most 30 m along the road per round, camera turns of 45 degrees
  messages      read by the other robot at the start of the next round
Each round both robots' camera images are saved, and an instance-segmentation
image is used to measure whether each evidence object is really in view.

Writes  real/runs/<episode_id>/r<NN>_uav.jpg, r<NN>_ugv.jpg, block_top.jpg
        real/runs/<episode_id>/states.json     what happened each round
        real/runs/<episode_id>_oracle.jsonl    the actions, one round per line
and fills "reference" in real/episodes/town03.jsonl with this run's totals.
"""
import heapq
import json
import math
import sys

import carla
from PIL import Image

from sim_lib import (FOV, REAL, UGV_EYE_M, Cameras, Frame, Sync, connect, instance_keys,
                     load_json, object_pixels, save_json, spawn_scene)

SIZE = (1280, 720)
SEEN_PIXELS = 150            # an object counts as seen when it covers this many pixels
DIRS = {(1, 0): "E", (1, 1): "NE", (0, 1): "N", (-1, 1): "NW", (-1, 0): "W", (-1, -1): "SW", (0, -1): "S", (1, -1): "SE"}


def dijkstra(nodes, edges, start):
    xy = {n["id"]: (n["x"], n["y"], n["z"]) for n in nodes}
    near = {n["id"]: [] for n in nodes}
    for a, b in edges:
        d = math.dist(xy[a], xy[b])
        near[a].append((b, d))
        near[b].append((a, d))
    dist, prev, heap = {start: 0.0}, {}, [(0.0, start)]
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist[u]:
            continue
        for v, w in near[u]:
            if d + w < dist.get(v, 1e18):
                dist[v], prev[v] = d + w, u
                heapq.heappush(heap, (d + w, v))
    return dist, prev, xy


def drone_step(cell, goal, blocked):
    """Best legal move (1 or 2 cells in one of 8 directions) towards the goal."""
    best = None
    for (dx, dy), name in DIRS.items():
        for cells in (2, 1):
            path = [[cell[0] + dx * s, cell[1] + dy * s, cell[2]] for s in range(1, cells + 1)]
            if any(not (0 <= p[0] < 16 and 0 <= p[1] < 16) or p in blocked for p in path):
                continue
            end = path[-1]
            left = (max(abs(goal[0] - end[0]), abs(goal[1] - end[1])), math.hypot(goal[0] - end[0], goal[1] - end[1]))
            if best is None or left < best[0]:
                best = (left, end, {"type": "MOVE", "dir": name, "cells": cells})
    return best[1], best[2]


def rgb(img):
    return Image.fromarray(img[:, :, 2::-1])


def main():
    path = REAL / "episodes" / "town03.jsonl"
    ep = json.loads(path.read_text().splitlines()[0])
    town = ep["episode_id"].split("_")[0]
    frame = Frame(load_json(REAL / "maps" / town / "frame.json"))
    grid = load_json(REAL / "maps" / town / "uav_grid.json")
    graph = load_json(REAL / "maps" / town / "road_graph.json")
    scene = load_json(REAL / "scenes" / (ep["scene_id"] + ".json"))
    cert = load_json(REAL / "certificates" / (ep["episode_id"] + ".json"))
    objects = {o["object_id"]: o for o in scene["objects"]}
    out = REAL / "runs" / ep["episode_id"]
    out.mkdir(parents=True, exist_ok=True)

    # ---- the oracle's plan ----
    uav_obj = next(e["object_id"] for e in ep["evidence"] if e["visible_to"] == ["uav"])
    ugv_obj = next(e["object_id"] for e in ep["evidence"] if e["visible_to"] == ["ugv"])
    cell = list(ep["start"]["uav"]["cell"])
    ox, oy = objects[uav_obj]["position"][:2]
    free_ij = [(i, j) for i in range(16) for j in range(16) if [i, j, cell[2]] not in grid["blocked"]]
    gi, gj = min(free_ij, key=lambda c: math.hypot(20 * c[0] - ox, 20 * c[1] - oy))
    uav_goal = [gi, gj, cell[2]]
    node, ugv_yaw = ep["start"]["ugv"]["node"], ep["start"]["ugv"]["yaw"]
    dist, prev, xy = dijkstra(graph["nodes"], graph["edges"], node)
    tx, ty = objects[ugv_obj]["position"][:2]
    views = [n for n in cert["objects"][ugv_obj]["road_points"] if n in dist and 12 <= math.hypot(xy[n][0] - tx, xy[n][1] - ty) <= 45]
    ugv_goal = min(views, key=lambda n: dist[n])
    route = [ugv_goal]
    while route[-1] != node:
        route.append(prev[route[-1]])
    route.reverse()
    bearing = math.degrees(math.atan2(ty - xy[ugv_goal][1], tx - xy[ugv_goal][0]))
    yaw_goal = int(round(bearing / 45.0)) * 45 % 360
    print("plan: drone %s -> %s; ground robot node %d -> %d (%.0f m), then face %d" % (cell, uav_goal, node, ugv_goal, dist[ugv_goal], yaw_goal))

    client, world = connect("Town03")
    log, states = [], []
    sent_bytes, uav_m, ugv_m, inbox, ugv_knows, uav_told, route_pos = 0, 0.0, 0.0, False, False, False, 0
    with Sync(world):
        actors = spawn_scene(world, frame, scene)
        for _ in range(10):
            world.tick()
        seg = Cameras(world, "instance_segmentation", 2, SIZE[0], SIZE[1], FOV)
        cam = Cameras(world, "rgb", 2, SIZE[0], SIZE[1], FOV)
        try:
            keys = instance_keys(world, seg, actors, frame, scene)
            top = Cameras(world, "rgb", 1, 900, 900, FOV)
            img = top.shoot([carla.Transform(frame.loc(150, 150, 150), carla.Rotation(pitch=-90, yaw=-90))], settle=12)[0]
            rgb(img).save(out / "block_top.jpg", quality=90)
            top.destroy()

            for rnd in range(1, ep["limits"]["rounds"] + 1):
                ux, uy, uz = 20 * cell[0], 20 * cell[1], grid["floor_m"] + grid["level_step_m"] * cell[2]
                gx, gy, gz = xy[node]
                poses = [carla.Transform(frame.loc(ux, uy, uz), frame.rot(ep["start"]["uav"]["yaw"], pitch=-90)),
                         carla.Transform(frame.loc(gx, gy, gz + UGV_EYE_M), frame.rot(ugv_yaw))]
                pictures = cam.shoot(poses, settle=12)
                counts = object_pixels(seg, poses, {e["object_id"]: actors[e["object_id"]] for e in ep["evidence"]}, keys)
                rgb(pictures[0]).save(out / ("r%02d_uav.jpg" % rnd), quality=90)
                rgb(pictures[1]).save(out / ("r%02d_ugv.jpg" % rnd), quality=90)
                pixels = {"uav": counts[0], "ugv": counts[1]}
                uav_sees = pixels["uav"][uav_obj] >= SEEN_PIXELS
                ugv_sees = pixels["ugv"][ugv_obj] >= SEEN_PIXELS
                got = inbox
                inbox = False
                ugv_knows = ugv_knows or got
                state = {"round": rnd, "uav": {"cell": list(cell), "xyz": [ux, uy, uz]},
                         "ugv": {"node": node, "xy": [gx, gy], "yaw": ugv_yaw}, "pixels": pixels,
                         "got_message": got, "message_bytes": sent_bytes, "uav_path_m": uav_m, "ugv_path_m": round(ugv_m, 1)}

                # drone action
                if uav_sees and not uav_told:
                    text = "Courtyard car at (%d, %d) is %s. Look in the tunnel at (%d, %d)." % (ox, oy, objects[uav_obj]["colour"], tx, ty)
                    act_uav = {"type": "SEND", "text": text}
                    sent_bytes += len(text.encode("utf-8"))
                    inbox = uav_told = True
                elif cell != uav_goal and not uav_told:      # its job is done once the message is sent
                    new, act_uav = drone_step(cell, uav_goal, grid["blocked"])
                    uav_m += 20 * math.hypot(new[0] - cell[0], new[1] - cell[1])
                    cell = new
                else:
                    act_uav = {"type": "WAIT"}
                # ground robot action
                if ugv_sees and ugv_knows:
                    act_ugv = {"type": "ANSWER", "option": ep["answer"]}
                elif route_pos < len(route) - 1:
                    go, metres = route_pos, 0.0
                    while go < len(route) - 1 and metres + math.dist(xy[route[go]], xy[route[go + 1]]) <= 30:
                        metres += math.dist(xy[route[go]], xy[route[go + 1]])
                        go += 1
                    route_pos, node, ugv_m = go, route[go], ugv_m + metres
                    act_ugv = {"type": "MOVE", "node": node}
                elif ugv_yaw != yaw_goal:
                    turn = (yaw_goal - ugv_yaw + 180) % 360 - 180
                    ugv_yaw = (ugv_yaw + (45 if turn > 0 else -45)) % 360
                    act_ugv = {"type": "LOOK", "yaw": ugv_yaw}
                else:
                    act_ugv = {"type": "WAIT"}
                log.append({"round": rnd, "uav": act_uav, "ugv": act_ugv})
                states.append(dict(state, actions={"uav": act_uav, "ugv": act_ugv}))
                print("round %2d  uav %-46s ugv %-28s uav px %s  ugv px %s" % (
                    rnd, json.dumps(act_uav)[:46], json.dumps(act_ugv), pixels["uav"], pixels["ugv"]))
                if act_ugv["type"] == "ANSWER":
                    break
            else:
                print("no answer within the round limit")
                return 1
        finally:
            cam.destroy()
            seg.destroy()

    total = round(uav_m + ugv_m)
    ep["reference"] = {"oracle_rounds": len(log), "oracle_path_m": total}
    path.write_text(json.dumps(ep, separators=(",", ":")) + "\n", encoding="utf-8")
    (REAL / "runs" / (ep["episode_id"] + "_oracle.jsonl")).write_text(
        "".join(json.dumps(line, separators=(",", ":")) + "\n" for line in log), encoding="utf-8")
    save_json(out / "states.json", {"episode_id": ep["episode_id"], "seen_pixels": SEEN_PIXELS, "rounds": states})
    print("answered %r in round %d; drone flew %.0f m, ground robot drove %.0f m, %d message bytes" % (
        ep["options"][ep["answer"]], len(log), uav_m, ugv_m, sent_bytes))
    return 0


if __name__ == "__main__":
    sys.exit(main())

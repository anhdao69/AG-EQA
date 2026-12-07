#!/usr/bin/env python3
"""Build a real AG-EQA data point in a running CARLA-Air simulator.

Usage:  python scripts/sim_build.py          (simulator must be running)

Steps, all measured in the simulator:
  1. drone grid      one ray per grid column finds the roof height -> blocked cells
  2. road graph      road points about 10 m apart, joined where the road continues
  3. scene           spawn the cars listed in SCENE below
  4. certificate     render every evidence object from every free drone cell
                     and every road point, and count its pixels
  5. write           real/maps, real/scenes, real/certificates, real/episodes
The oracle numbers in the episode ("reference") are filled in by sim_run.py.
"""
import math
import sys
import time

import carla
import numpy as np

from sim_lib import (REAL, UGV_EYE_M, Cameras, Frame, Sync, clear_scene, connect, instance_keys,
                     look_at, object_pixels, save_json, spawn_scene)

TOWN = "town03"
EPISODE_ID, SCENE_ID = "town03_000001", "town03_s0001"
# Where the 300 x 300 m block sits in CARLA's Town03 (CARLA x east, y south).
FRAME = {"carla_map": "Town03", "carla_x_of_origin": -60.0, "carla_y_of_origin": 75.0}
GRID = {"size": [16, 16, 6], "spacing_m": 20, "floor_m": 30, "level_step_m": 10}
ROOF_MARGIN_M = 3.0      # a cell is blocked if it is less than this above a roof
NODE_GAP_M, EDGE_REACH_M, EDGE_SNAP_M = 9.5, 18.0, 5.0
PROBE = {"size": 256, "fov": 20, "min_pixels": 5, "cameras": 12}
MARGIN_M = 60            # also test this far outside the block, to show the boundary does not matter

# Objects, in block coordinates. z is filled in from the simulator.
SCENE = [
    {"object_id": "car_001", "type": "car", "colour": "red", "position": [12.5, 240.0], "yaw": 0, "zone": "hidden_from_street"},
    {"object_id": "car_002", "type": "car", "colour": "white", "position": [288.0, 249.0], "yaw": 245, "zone": "covered"},
    {"object_id": "car_003", "type": "car", "colour": "red", "position": [190.0, 266.0], "yaw": 0, "zone": "open"},
    {"object_id": "van_004", "type": "van", "colour": "white", "position": [65.0, 228.0], "yaw": 90, "zone": "open"},
    {"object_id": "car_005", "type": "car", "colour": "blue", "position": [125.0, 205.0], "yaw": 0, "zone": "open"},
    {"object_id": "building_01", "type": "building", "colour": "grey", "position": [22.0, 247.0], "yaw": 0, "zone": "open"},
    {"object_id": "tunnel_01", "type": "tunnel", "colour": "grey", "position": [288.0, 200.0], "yaw": 90, "zone": "open"},
]
EVIDENCE = ["car_001", "car_002"]
QUESTION = {
    "question_type": "compare",
    "question": "Is the car in the tunnel the same colour as the car in the courtyard?",
    "options": ["Yes", "No", "There is no car in the tunnel", "There is no car in the courtyard"],
    "answer": 1,
}
START = {"uav": {"cell": [5, 9, 1], "yaw": 90, "gimbal": "nadir"}, "ugv_near": [65.0, 270.0], "ugv_yaw": 0}
LIMITS = {"rounds": 60, "message_bytes": 16000, "uav_floor_m": 30}


def build_grid(world, frame):
    """Blocked cells: those inside or just above something solid."""
    n_i, n_j, n_k = GRID["size"]
    blocked, roofs = [], {}
    for i in range(n_i):
        for j in range(n_j):
            x, y = GRID["spacing_m"] * i, GRID["spacing_m"] * j
            hits = world.cast_ray(frame.loc(x, y, 250.0), frame.loc(x, y, -5.0))
            roofs[(i, j)] = max((h.location.z for h in hits), default=0.0)
    for k in range(n_k):
        for j in range(n_j):
            for i in range(n_i):
                if GRID["floor_m"] + GRID["level_step_m"] * k < roofs[(i, j)] + ROOF_MARGIN_M:
                    blocked.append([i, j, k])
    return dict(GRID, blocked=blocked), max(roofs.values())


def build_roads(world, frame, keep_clear=()):
    """Road points about 10 m apart inside the block, and the edges between them.

    Points are picked greedily from CARLA's lane centre lines, so one point
    stands for all lanes of a road at that place. Two points are joined when
    driving on from one (along any lane, in either direction) passes the other.
    """
    cmap = world.get_map()
    picked, wps = [], []
    for wp in sorted(cmap.generate_waypoints(2.0), key=lambda w: (w.road_id, w.lane_id, w.s)):
        if wp.lane_type != carla.LaneType.Driving:
            continue
        x, y, z = frame.block(wp.transform.location)
        if not (0 <= x <= 300 and 0 <= y <= 300):
            continue
        if any(math.hypot(x - cx, y - cy) < 3.5 for cx, cy in keep_clear):     # not inside a parked car
            continue
        if all(math.hypot(x - px, y - py) >= NODE_GAP_M or abs(z - pz) > 3 for px, py, pz in picked):
            picked.append((x, y, z))
            wps.append(wp)

    def side_lanes(wp):
        out = [wp]
        for step in ("get_left_lane", "get_right_lane"):
            cur = wp
            for _ in range(3):
                cur = getattr(cur, step)()
                if cur is None or cur.lane_type != carla.LaneType.Driving:
                    break
                out.append(cur)
        return out

    edges = set()
    for a, wp in enumerate(wps):
        for start in side_lanes(wp):
            front = [start]
            for _ in range(int(EDGE_REACH_M / 2)):
                nxt = []
                for cur in front:
                    for q in cur.next(2.0):
                        qx, qy, qz = frame.block(q.transform.location)
                        hit = [(math.hypot(qx - px, qy - py), b) for b, (px, py, pz) in enumerate(picked)
                               if b != a and abs(qz - pz) < 3 and math.hypot(qx - px, qy - py) < EDGE_SNAP_M]
                        if hit:
                            b = min(hit)[1]
                            edges.add((min(a, b), max(a, b)))
                        else:
                            nxt.append(q)
                front = nxt
    edges = sorted(edges)
    # keep the largest connected part, then renumber
    near = {n: set() for n in range(len(picked))}
    for a, b in edges:
        near[a].add(b)
        near[b].add(a)
    best, seen = set(), set()
    for start in near:
        if start in seen:
            continue
        part, todo = {start}, [start]
        while todo:
            for v in near[todo.pop()]:
                if v not in part:
                    part.add(v)
                    todo.append(v)
        seen |= part
        best = max(best, part, key=len)
    order = sorted(best)
    new_id = {old: new for new, old in enumerate(order)}
    nodes = [{"id": new_id[o], "x": round(picked[o][0], 1), "y": round(picked[o][1], 1), "z": round(picked[o][2], 1)} for o in order]
    edges = [[new_id[a], new_id[b]] for a, b in edges if a in new_id and b in new_id]
    return {"nodes": nodes, "edges": edges}


def park_at_kerb(world, frame, obj):
    """Move an open-street vehicle from the lane to the kerb beside it."""
    x, y = obj["position"][:2]
    wp = world.get_map().get_waypoint(frame.loc(x, y, 0.0))
    while True:
        right = wp.get_right_lane()
        if right is None or right.lane_type != carla.LaneType.Driving or right.lane_id * wp.lane_id < 0:
            break
        wp = right
    side, tf = wp.transform.get_right_vector(), wp.transform
    shift = wp.lane_width / 2 + 1.6
    bx, by, _ = frame.block(carla.Location(tf.location.x + side.x * shift, tf.location.y + side.y * shift, tf.location.z))
    return [round(bx, 1), round(by, 1), round(tf.location.z, 2)], int(round(-tf.rotation.yaw)) % 360


def ground_height(world, frame, obj):
    x, y = obj["position"][:2]
    wp = world.get_map().get_waypoint(frame.loc(x, y, 0.0), project_to_road=False)
    if wp is not None:                       # on a road (also inside the tunnel)
        return wp.transform.location.z
    hits = world.cast_ray(frame.loc(x, y, 250.0), frame.loc(x, y, -5.0))
    return hits[0].location.z if hits else 0.0


def probe(cams, keys, obj, actor, positions, frame):
    """Pixels of `obj` seen from each position when the camera looks straight at it."""
    x, y, z = obj["position"]
    target = frame.loc(x, y, z + 0.7)
    oid, counts = obj["object_id"], []
    for n in range(0, len(positions), PROBE["cameras"]):
        batch = [frame.loc(*p) for p in positions[n:n + PROBE["cameras"]]]
        views = [carla.Transform(src, look_at(src, target)) for src in batch]
        counts += [row[oid] for row in object_pixels(cams, views, {oid: actor}, keys)]
    return counts


def outside_block(world, frame):
    """Road points and drone cells in a band of MARGIN_M around the block."""
    roads = []
    for wp in world.get_map().generate_waypoints(5.0):
        x, y, z = frame.block(wp.transform.location)
        inside = 0 <= x <= 300 and 0 <= y <= 300
        if wp.lane_type == carla.LaneType.Driving and not inside and -MARGIN_M <= x <= 300 + MARGIN_M and -MARGIN_M <= y <= 300 + MARGIN_M:
            roads.append((x, y, z + UGV_EYE_M))
    step, extra = GRID["spacing_m"], MARGIN_M // GRID["spacing_m"]
    cells = [(step * i, step * j, GRID["floor_m"] + GRID["level_step_m"] * k)
             for k in range(GRID["size"][2]) for j in range(-extra, 16 + extra) for i in range(-extra, 16 + extra)
             if not (0 <= i < 16 and 0 <= j < 16)]
    return roads, cells


def main():
    client, world = connect("Town03")
    frame = Frame(FRAME)
    clear_scene(world)           # cars left from an earlier run would be measured as ground
    for _ in range(5):
        world.wait_for_tick(10)
    t0 = time.time()

    grid, tallest = build_grid(world, frame)
    free = [[i, j, k] for k in range(GRID["size"][2]) for j in range(GRID["size"][1]) for i in range(GRID["size"][0])
            if [i, j, k] not in grid["blocked"]]
    print("grid: %d blocked cells, %d free, tallest roof %.0f m  (%.0f s)" % (len(grid["blocked"]), len(free), tallest, time.time() - t0))

    objects = []
    for spec in SCENE:
        obj = dict(spec)
        if spec["zone"] == "open" and spec["type"] in ("car", "van"):
            obj["position"], obj["yaw"] = park_at_kerb(world, frame, spec)
        else:
            obj["position"] = [spec["position"][0], spec["position"][1], round(ground_height(world, frame, spec), 2)]
        objects.append(obj)
    vehicles = [o["position"][:2] for o in objects if o["type"] in ("car", "van")]
    roads = build_roads(world, frame, keep_clear=vehicles)
    print("roads: %d points, %d edges" % (len(roads["nodes"]), len(roads["edges"])))
    scene = {"scene_id": SCENE_ID, "objects": objects}
    by_id = {o["object_id"]: o for o in objects}

    cell_xyz = [(GRID["spacing_m"] * i, GRID["spacing_m"] * j, GRID["floor_m"] + GRID["level_step_m"] * k) for i, j, k in free]
    node_xyz = [(n["x"], n["y"], n["z"] + UGV_EYE_M) for n in roads["nodes"]]
    cert_detail = {"episode_id": EPISODE_ID, "method": "instance-segmentation camera aimed at the object, rendered with and without the object, "
                   "%d x %d px, %d degree lens; seen = at least %d pixels" % (PROBE["size"], PROBE["size"], PROBE["fov"], PROBE["min_pixels"]),
                   "drone_cells_tested": len(free), "road_points_tested": len(node_xyz), "objects": {}}
    evidence = []
    out_roads, out_cells = outside_block(world, frame)
    with Sync(world):
        actors = spawn_scene(world, frame, scene)
        for _ in range(10):
            world.tick()
        cams = Cameras(world, "instance_segmentation", PROBE["cameras"], PROBE["size"], PROBE["size"], PROBE["fov"])
        try:
            keys = instance_keys(world, cams, actors, frame, scene)
            for oid in EVIDENCE:
                t1 = time.time()
                from_cells = probe(cams, keys, by_id[oid], actors[oid], cell_xyz, frame)
                from_nodes = probe(cams, keys, by_id[oid], actors[oid], node_xyz, frame)
                seen_cells = [(c, p) for c, p in zip(free, from_cells) if p >= PROBE["min_pixels"]]
                seen_nodes = [(n["id"], p) for n, p in zip(roads["nodes"], from_nodes) if p >= PROBE["min_pixels"]]
                cert_detail["objects"][oid] = {
                    "drone_cells_seeing_it": len(seen_cells),
                    "road_points_seeing_it": len(seen_nodes),
                    "best_drone_cells": [c for c, _ in sorted(seen_cells, key=lambda s: -s[1])[:8]],
                    "road_points": [n for n, _ in sorted(seen_nodes, key=lambda s: -s[1])],
                }
                visible_to = (["uav"] if seen_cells else []) + (["ugv"] if seen_nodes else [])
                # The robot that must NOT see this object: test it outside the block too.
                beyond = {"margin_m": MARGIN_M}
                if not seen_nodes:
                    counts = probe(cams, keys, by_id[oid], actors[oid], out_roads, frame)
                    beyond.update(road_points_tested=len(out_roads), road_points_seeing_it=sum(p >= PROBE["min_pixels"] for p in counts))
                if not seen_cells:
                    counts = probe(cams, keys, by_id[oid], actors[oid], out_cells, frame)
                    beyond.update(drone_cells_tested=len(out_cells), drone_cells_seeing_it=sum(p >= PROBE["min_pixels"] for p in counts))
                cert_detail["objects"][oid]["outside_block"] = beyond
                print("%s outside the block (%d m band): %s" % (oid, MARGIN_M, {k: v for k, v in beyond.items() if k != "margin_m"}))
                evidence.append({"object_id": oid, "zone": by_id[oid]["zone"], "visible_to": visible_to})
                print("%s: seen from %d of %d drone cells and %d of %d road points -> %s  (%.0f s)" % (
                    oid, len(seen_cells), len(free), len(seen_nodes), len(node_xyz), visible_to, time.time() - t1))
        finally:
            cams.destroy()

    sx, sy = START["ugv_near"]
    start_node = min(roads["nodes"], key=lambda n: math.hypot(n["x"] - sx, n["y"] - sy))["id"]
    seen = [e["visible_to"] for e in evidence]
    episode = {
        "episode_id": EPISODE_ID, "scene_id": SCENE_ID, **QUESTION,
        "start": {"uav": START["uav"], "ugv": {"node": start_node, "yaw": START["ugv_yaw"]}},
        "limits": LIMITS,
        "evidence": evidence,
        "certificate": {"uav_alone": all("uav" in s for s in seen), "ugv_alone": all("ugv" in s for s in seen),
                        "blind_guess": False, "team_oracle": all(len(s) > 0 for s in seen)},
        "reference": {"oracle_rounds": 1, "oracle_path_m": 0},
    }
    assert START["uav"]["cell"] in free, "drone start cell is blocked"
    save_json(REAL / "maps" / TOWN / "frame.json", FRAME)
    save_json(REAL / "maps" / TOWN / "uav_grid.json", grid)
    save_json(REAL / "maps" / TOWN / "road_graph.json", roads)
    save_json(REAL / "scenes" / (SCENE_ID + ".json"), scene)
    save_json(REAL / "certificates" / (EPISODE_ID + ".json"), cert_detail)
    (REAL / "episodes").mkdir(parents=True, exist_ok=True)
    import json
    (REAL / "episodes" / "town03.jsonl").write_text(json.dumps(episode, separators=(",", ":")) + "\n", encoding="utf-8")
    print("certificate:", episode["certificate"])
    ok = episode["certificate"] == {"uav_alone": False, "ugv_alone": False, "blind_guess": False, "team_oracle": True}
    print("question %s" % ("is VALID: it needs both robots" if ok else "is NOT valid: move the objects and build again"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

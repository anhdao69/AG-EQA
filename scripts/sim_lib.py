"""Shared helpers for the CARLA-Air scripts (sim_build.py, sim_run.py).

Block coordinates (used in every data file):  x east, y north, z up, metres,
origin at the south-west corner of the 300 x 300 m block, yaw 0 = east,
yaw 90 = north.
CARLA coordinates: x east, y SOUTH, yaw clockwise seen from above.
real/maps/<town>/frame.json says where the block sits in the CARLA map.
"""
import json
import math
import queue
from pathlib import Path

import carla
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "real"
BLUEPRINTS = {"car": "vehicle.tesla.model3", "van": "vehicle.mercedes.sprinter"}
RGB = {"red": "200,20,20", "white": "240,240,240", "blue": "25,70,200"}
UGV_EYE_M = 1.5          # height of the ground robot's camera above the road
FOV = 90                 # field of view of both robots' cameras, degrees


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data, compact_lists=True):
    """2-space JSON, with short lists and flat objects kept on one line."""
    text = json.dumps(data, indent=2)
    if compact_lists:
        import re
        text = re.sub(r"\[\s+([^\[\]{}]*?)\s+\]", lambda m: "[" + " ".join(m.group(1).split()) + "]", text)
        text = re.sub(r"\{\s+([^\[\]{}]*?)\s+\}", lambda m: "{" + " ".join(m.group(1).split()) + "}", text)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text + "\n", encoding="utf-8")


class Frame:
    """Converts between block coordinates and CARLA coordinates."""

    def __init__(self, spec):
        self.x0, self.y0 = spec["carla_x_of_origin"], spec["carla_y_of_origin"]

    def loc(self, x, y, z=0.0):
        return carla.Location(float(self.x0 + x), float(self.y0 - y), float(z))

    def block(self, location):
        return (location.x - self.x0, self.y0 - location.y, location.z)

    @staticmethod
    def rot(yaw=0.0, pitch=0.0):
        return carla.Rotation(pitch=float(pitch), yaw=float(-yaw), roll=0.0)


def connect(town="Town03", port=2000):
    client = carla.Client("localhost", port)
    client.set_timeout(120)
    world = client.get_world()
    if not world.get_map().name.endswith(town):
        settings = world.get_settings()          # load_world hangs in synchronous mode
        settings.synchronous_mode = False
        world.apply_settings(settings)
        client.load_world(town)
        import time
        time.sleep(8)
        world = client.get_world()
    return client, world


class Sync:
    """Synchronous mode for the duration of a `with` block, then back to normal."""

    def __init__(self, world, dt=0.05):
        self.world, self.dt = world, dt

    def __enter__(self):
        s = self.world.get_settings()
        s.synchronous_mode, s.fixed_delta_seconds = True, self.dt
        self.world.apply_settings(s)
        return self

    def __exit__(self, *exc):
        s = self.world.get_settings()
        s.synchronous_mode, s.fixed_delta_seconds = False, None
        self.world.apply_settings(s)


def look_at(src, dst):
    """Rotation that points a camera at `dst` from `src` (CARLA locations)."""
    dx, dy, dz = dst.x - src.x, dst.y - src.y, dst.z - src.z
    return carla.Rotation(pitch=math.degrees(math.atan2(dz, math.hypot(dx, dy))),
                          yaw=math.degrees(math.atan2(dy, dx)), roll=0.0)


class Cameras:
    """A set of cameras that are moved, then all read on the same simulator tick."""

    def __init__(self, world, kind, count, width, height, fov):
        bp = world.get_blueprint_library().find("sensor.camera." + kind)
        for key, value in (("image_size_x", width), ("image_size_y", height), ("fov", fov)):
            bp.set_attribute(key, str(value))
        self.world, self.queues, self.cams = world, [], []
        for _ in range(count):
            cam = world.spawn_actor(bp, carla.Transform(carla.Location(0, 0, 500)))
            q = queue.Queue()
            cam.listen(q.put)
            self.cams.append(cam)
            self.queues.append(q)

    def shoot(self, transforms, settle=2):
        """Place cameras, tick, and return one BGRA array per transform."""
        for cam, tf in zip(self.cams, transforms):
            cam.set_transform(tf)
        frame = None
        for _ in range(settle):
            frame = self.world.tick()
        out = []
        for q in self.queues[:len(transforms)]:
            while True:
                img = q.get(timeout=30)
                if img.frame >= frame:
                    break
            out.append(np.frombuffer(img.raw_data, np.uint8).reshape(img.height, img.width, 4).copy())
        for q in self.queues[len(transforms):]:
            while not q.empty():
                q.get()
        return out

    def destroy(self):
        for cam in self.cams:
            cam.stop()
            cam.destroy()


def clear_scene(world):
    for actor in world.get_actors().filter("vehicle.*"):
        actor.destroy()


def spawn_scene(world, frame, scene):
    """Spawn every car and van of a scene file. Returns {object_id: actor}."""
    clear_scene(world)
    library, actors = world.get_blueprint_library(), {}
    for obj in scene["objects"]:
        if obj["type"] not in BLUEPRINTS:
            continue
        bp = library.find(BLUEPRINTS[obj["type"]])
        if bp.has_attribute("color"):
            bp.set_attribute("color", RGB[obj["colour"]])
        x, y, z = obj["position"]
        tf = carla.Transform(frame.loc(x, y, z + 0.3), frame.rot(obj["yaw"]))
        actor = world.spawn_actor(bp, tf)
        actor.set_simulate_physics(False)
        actors[obj["object_id"]] = actor
    return actors


def instance_keys(world, cams, actors, frame, scene):
    """Find the colour each evidence actor has in instance-segmentation images.

    A camera is put 9 m in front of and 5 m above each actor's position; the
    most common pixel value in the middle of the picture is that actor.
    """
    keys = {}
    for obj in scene["objects"]:
        if obj["object_id"] not in actors:
            continue
        x, y, z = obj["position"]
        target = frame.loc(x, y, z + 0.7)
        best = None
        for bearing in (obj["yaw"], obj["yaw"] + 180):   # try from the front, then the back
            src = frame.loc(x + 7 * math.cos(math.radians(bearing)), y + 7 * math.sin(math.radians(bearing)), z + 2.2)
            img = cams.shoot([carla.Transform(src, look_at(src, target))], settle=3)[0]
            h, w = img.shape[:2]
            mid = img[h // 2 - 12:h // 2 + 12, w // 2 - 12:w // 2 + 12, :3].reshape(-1, 3)
            values, counts = np.unique(mid, axis=0, return_counts=True)
            if best is None or counts.max() > best[1]:
                best = (tuple(int(v) for v in values[counts.argmax()]), counts.max())
        keys[obj["object_id"]] = best[0]
    return keys


def object_pixels(cams, transforms, actors, keys, settle=3):
    """Pixels each actor covers in each camera: [{object_id: pixels}, ...].

    Every view is rendered twice, with the actors in place and with them moved
    out of sight. Only pixels that have the actor's colour in the first picture
    and not in the second are counted, so nothing else that happens to share
    the colour can be mistaken for the actor.
    """
    shown = cams.shoot(transforms, settle=settle)
    home = {oid: actor.get_transform() for oid, actor in actors.items()}
    for oid, actor in actors.items():
        t = home[oid]
        actor.set_transform(carla.Transform(carla.Location(t.location.x, t.location.y, t.location.z - 500), t.rotation))
    hidden = cams.shoot(transforms, settle=settle)
    for oid, actor in actors.items():
        actor.set_transform(home[oid])
    out = []
    for a, b in zip(shown, hidden):
        row = {}
        for oid in actors:
            key = np.array(keys[oid], np.uint8)
            row[oid] = int((np.all(a[:, :, :3] == key, axis=2) & ~np.all(b[:, :, :3] == key, axis=2)).sum())
        out.append(row)
    return out

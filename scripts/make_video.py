#!/usr/bin/env python3
"""Render a schematic top-down replay of one AG-EQA run as a video.

Usage:  python3 scripts/make_video.py

Reads   episodes/example.jsonl, the scene, the two maps and
        runs/<episode_id>_oracle.jsonl
Writes  media/example.mp4 and media/example.gif

The run is replayed and checked first (legal moves, 45-degree turns, rounds
and path length equal to the episode's "reference"). Then every frame is
drawn with Pillow and piped to ffmpeg. This is a diagram, not simulator
footage. Needs: Pillow, and ffmpeg on the PATH.
"""
import json
import math
import subprocess
import sys
from collections import deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent

# ---- picture settings ------------------------------------------------------
W, H, S, FPS = 1280, 720, 2, 24          # S = supersampling factor
INTRO, ROUND, ANIM, OUTRO = 3.5, 2.6, 1.5, 4.5   # seconds
X0, Y0, SPAN = 45, 5, 230                # part of the block shown (metres)
SC = (H - 40) / SPAN                     # pixels per metre
PANEL_X = 744                            # left edge of the text panel

# ---- things the data files do not hold (see README, "Structure sizes") -----
BOXES = {                                # footprints: x0, y0, x1, y1 in metres
    "building_01": (110, 95, 170, 125),
    "yard": (125, 65, 155, 95),
    "support_w": (175, 150, 215, 210),
    "support_e": (225, 150, 265, 210),
    "bridge_01": (175, 150, 265, 210),
}
GROUND_BLOCKERS = [BOXES[k] for k in ("building_01", "yard", "support_w", "support_e")]
FOV = 90                                 # camera field of view, degrees
UGV_RANGE = 70                           # how far the view fan is drawn, metres
ROAD_W = 8
NORTH_SOUTH = {"car_052", "van_044"}     # vehicles drawn pointing north

INK, GREY, LIGHT = (31, 41, 55), (107, 114, 128), (229, 231, 235)
UAV_C, UGV_C, MSG_C, OK_C = (124, 58, 237), (13, 148, 136), (217, 119, 6), (22, 163, 74)
PAINT = {"red": (214, 47, 47), "white": (255, 255, 255), "blue": (47, 111, 214),
         "grey": (124, 135, 152), "brown": (139, 90, 43)}
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")


def font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(str(FONT_DIR / name), int(size * S))
    except OSError:
        return ImageFont.load_default(int(size * S))


def px(x, y):
    """Map metres -> picture pixels (supersampled)."""
    return ((20 + (x - X0) * SC) * S, (20 + (Y0 + SPAN - y) * SC) * S)


def box_px(b):
    (ax, ay), (bx, by) = px(b[0], b[3]), px(b[2], b[1])
    return [ax, ay, bx, by]


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_lines(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


# ---- geometry --------------------------------------------------------------
def ray_reach(ox, oy, deg, limit):
    """How far a ground-level ray travels before it hits a wall or building."""
    dx, dy = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    best = limit
    for x0, y0, x1, y1 in GROUND_BLOCKERS:
        t_in, t_out, miss = 0.0, best, False
        for o, d, lo, hi in ((ox, dx, x0, x1), (oy, dy, y0, y1)):
            if abs(d) < 1e-9:
                miss = miss or not lo <= o <= hi
            else:
                a, b = sorted(((lo - o) / d, (hi - o) / d))
                t_in, t_out = max(t_in, a), min(t_out, b)
        if not miss and t_in <= t_out:
            best = min(best, t_in)
    return best


def ugv_sees(pos, yaw, target):
    """Clear line of sight, and the target is inside the image (not on its edge)."""
    dx, dy = target[0] - pos[0], target[1] - pos[1]
    dist, bearing = math.hypot(dx, dy), math.degrees(math.atan2(dy, dx))
    off = abs((bearing - yaw + 180) % 360 - 180)
    return off < FOV / 2 - 1e-6 and ray_reach(pos[0], pos[1], bearing, dist) >= dist - 1e-6


def uav_sees(pos, gimbal, obj):
    """Looking straight down: the object is in the open sky and inside the footprint."""
    half = pos[2] * math.tan(math.radians(FOV / 2))
    x, y = obj["position"][:2]
    return (gimbal == "nadir" and obj["zone"] != "covered"
            and abs(x - pos[0]) <= half and abs(y - pos[1]) <= half)


def shortest_path(edges, a, b):
    near = {}
    for u, v in edges:
        near.setdefault(u, []).append(v)
        near.setdefault(v, []).append(u)
    prev, todo = {a: None}, deque([a])
    while todo:
        u = todo.popleft()
        for v in near.get(u, []):
            if v not in prev:
                prev[v] = u
                todo.append(v)
    path = [b]
    while path[-1] != a:
        path.append(prev[path[-1]])
    return path[::-1]


# ---- replay the run --------------------------------------------------------
def replay(ep, scene, grid, graph, run):
    """Check every action and return one record per round for drawing."""
    xy = {n["id"]: (n["x"], n["y"]) for n in graph["nodes"]}
    objects = {o["object_id"]: o for o in scene["objects"]}
    evidence = [objects[e["object_id"]] for e in ep["evidence"]]
    cell = ep["start"]["uav"]["cell"]
    uav = (grid["spacing_m"] * cell[0], grid["spacing_m"] * cell[1],
           grid["floor_m"] + grid["level_step_m"] * cell[2])
    node, yaw = ep["start"]["ugv"]["node"], ep["start"]["ugv"]["yaw"]
    seen, sent, drove, inbox, rounds, answer = {}, 0, 0, False, [], None
    for n, step in enumerate(run, start=1):
        assert step["round"] == n, "rounds must be numbered 1, 2, 3, ..."
        for o in evidence:   # what each robot sees in the image it gets this round
            if uav_sees(uav, ep["start"]["uav"]["gimbal"], o):
                seen.setdefault(o["object_id"], ("drone", n))
            if ugv_sees(xy[node], yaw, o["position"]):
                seen.setdefault(o["object_id"], ("ground robot", n))
        rec = {"n": n, "uav_xyz": uav, "from": xy[node], "yaw0": yaw, "path": [xy[node]],
               "seen": dict(seen), "got_msg": inbox, "msg": None}
        inbox = False
        act = step["uav"]
        if act["type"] == "SEND":
            sent += len(act["text"].encode("utf-8"))
            assert sent <= ep["limits"]["message_bytes"], "message limit exceeded"
            rec["msg"], inbox = act["text"], True
            rec["uav_text"] = "Sends: “%s”" % act["text"]
        else:
            assert act["type"] == "WAIT", "this replay handles SEND and WAIT for the drone"
            rec["uav_text"] = "Waits"
        act = step["ugv"]
        if act["type"] == "MOVE":
            path = shortest_path(graph["edges"], node, act["node"])
            metres = sum(math.dist(xy[a], xy[b]) for a, b in zip(path, path[1:]))
            assert metres <= 30, "a ground move may cover at most 30 m"
            rec["path"], node, drove = [xy[p] for p in path], act["node"], drove + metres
            rec["ugv_text"] = "Moves to road point %d (%d m)" % (node, metres)
        elif act["type"] == "LOOK":
            assert abs((act["yaw"] - yaw + 180) % 360 - 180) == 45, "one turn is 45 degrees"
            yaw = act["yaw"]
            rec["ugv_text"] = "Turns its camera to %d°" % yaw
        elif act["type"] == "ANSWER":
            answer = act["option"]
            rec["ugv_text"] = "Answers %s: “%s”" % ("ABCD"[answer], ep["options"][answer])
        else:
            raise AssertionError("unknown action %r" % act["type"])
        if rec["got_msg"]:
            rec["ugv_text"] = "Gets the message. " + rec["ugv_text"]
        rec.update(yaw1=yaw, sent=sent, drove=drove)
        rounds.append(rec)
    assert answer == ep["answer"], "the run does not end with the correct answer"
    assert len(seen) == len(evidence), "the team answered without seeing all the evidence"
    assert len(rounds) == ep["reference"]["oracle_rounds"], "rounds differ from reference"
    assert drove == ep["reference"]["oracle_path_m"], "path length differs from reference"
    return rounds, objects


# ---- drawing ---------------------------------------------------------------
def wrap(draw, text, fnt, width):
    lines, line = [], ""
    for word in text.split():
        trial = (line + " " + word).strip()
        if draw.textlength(trial, font=fnt) <= width * S or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + [line]


def write(draw, x, y, text, fnt, fill=INK, width=512, gap=1.35):
    """Draw wrapped text at panel position (x, y); return the y below it."""
    for line in wrap(draw, text, fnt, width):
        draw.text((x * S, y * S), line, font=fnt, fill=fill)
        y += fnt.size / S * gap
    return y


def draw_vehicle(draw, obj, scale=2.2):
    x, y = obj["position"][:2]
    long, wide = 4.5 * scale / 2, 1.8 * scale / 2
    if obj["object_id"] in NORTH_SOUTH:
        long, wide = wide, long
    draw.rounded_rectangle(box_px((x - long, y - wide, x + long, y + wide)), radius=3 * S,
                           fill=PAINT[obj["colour"]], outline=INK, width=S)


def base_map(scene, grid, graph, objects):
    img = Image.new("RGB", (W * S, H * S), (255, 255, 255))
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle([12 * S, 12 * S, (H - 12) * S, (H - 12) * S], radius=10 * S, fill=(240, 242, 245))
    for i in range(grid["size"][0]):                       # drone grid, seen from above
        for j in range(grid["size"][1]):
            x, y = grid["spacing_m"] * i, grid["spacing_m"] * j
            if X0 + 3 < x < X0 + SPAN - 3 and Y0 + 3 < y < Y0 + SPAN - 3:
                cx, cy = px(x, y)
                d.ellipse([cx - 2 * S, cy - 2 * S, cx + 2 * S, cy + 2 * S], fill=(200, 205, 214))
    xy = {n["id"]: (n["x"], n["y"]) for n in graph["nodes"]}
    road = int(ROAD_W * SC * S)
    lines = [(xy[a], xy[b]) for a, b in graph["edges"]] + [((220, 150), (220, 228))]
    for a, b in lines:
        d.line([px(*a), px(*b)], fill=(203, 208, 215), width=road)
    for x, y in xy.values():
        cx, cy = px(x, y)
        d.ellipse([cx - road / 2, cy - road / 2, cx + road / 2, cy + road / 2], fill=(203, 208, 215))
        d.ellipse([cx - 2.5 * S, cy - 2.5 * S, cx + 2.5 * S, cy + 2.5 * S], fill=(120, 128, 140))
    d.rectangle(box_px(BOXES["yard"]), fill=(232, 224, 205))
    d.rectangle(box_px(BOXES["building_01"]), fill=PAINT["grey"], outline=INK, width=S)
    for key in ("support_w", "support_e"):
        d.rectangle(box_px(BOXES[key]), fill=(176, 182, 192))
    for obj in scene["objects"]:
        if obj["type"] in ("car", "van"):
            draw_vehicle(d, obj)
    d.rectangle(box_px(BOXES["bridge_01"]), fill=(75, 85, 99, 105), outline=(55, 65, 81), width=S)
    d.rectangle(box_px(BOXES["yard"]), outline=PAINT["brown"], width=3 * S)
    small, tiny = font(12, True), font(10.5)
    labels = [(140, 110, "building, 45 m", (255, 255, 255), small), (140, 59, "walled yard", PAINT["brown"], small),
              (220, 217, "road bridge", INK, small), (140, 69.3, "car_031", INK, tiny), (243, 180, "car_052", (255, 255, 255), tiny),
              (200, 147, "car_019", GREY, tiny), (165, 91, "van_044", GREY, tiny), (100, 57, "car_007", GREY, tiny)]
    for x, y, text, fill, fnt in labels:
        cx, cy = px(x, y)
        d.text((cx, cy), text, font=fnt, fill=fill, anchor="mm")
    ax, ay = px(X0 + 10, Y0 + 9)                           # scale bar and north arrow
    bx, _ = px(X0 + 60, Y0 + 9)
    d.line([ax, ay, bx, ay], fill=INK, width=2 * S)
    d.text(((ax + bx) / 2, ay - 9 * S), "50 m", font=tiny, fill=INK, anchor="mm")
    nx, ny = px(X0 + SPAN - 12, Y0 + SPAN - 20)
    d.polygon([(nx, ny - 9 * S), (nx - 5 * S, ny + 5 * S), (nx + 5 * S, ny + 5 * S)], fill=INK)
    d.text((nx, ny + 13 * S), "N", font=small, fill=INK, anchor="mm")
    return img


def along(path, t):
    """Point a fraction t (0..1) of the way along a list of points."""
    if len(path) == 1:
        return path[0]
    pos = t * (len(path) - 1)
    i = min(int(pos), len(path) - 2)
    (ax, ay), (bx, by), f = path[i], path[i + 1], pos - i
    return (ax + (bx - ax) * f, ay + (by - ay) * f)


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def draw_frame(base, ep, objects, rounds, sec, start_xy):
    total = INTRO + ROUND * len(rounds)
    done = sec >= total
    idx = min(len(rounds) - 1, max(0, int((sec - INTRO) / ROUND)))
    rec = rounds[idx]
    intro = sec < INTRO
    t = 0.0 if intro else (1.0 if done else ease((sec - INTRO - idx * ROUND) / ANIM))
    ugv = along(rec["path"], t)
    yaw = rec["yaw0"] + ((rec["yaw1"] - rec["yaw0"] + 180) % 360 - 180) * t
    uav = rec["uav_xyz"]
    seen = {} if intro else rec["seen"]

    img = base.copy()
    d = ImageDraw.Draw(img, "RGBA")
    # ground robot's view: a fan of rays cut off by walls and buildings
    fan = [px(*ugv)]
    for k in range(61):
        a = yaw - FOV / 2 + FOV * k / 60
        r = ray_reach(ugv[0], ugv[1], a, UGV_RANGE)
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        for o, d_, lo, hi in ((ugv[0], ca, X0 - 2, X0 + SPAN + 2), (ugv[1], sa, Y0 - 2, Y0 + SPAN + 2)):
            if abs(d_) > 1e-9:               # stop the fan at the edge of the map tile
                r = min(r, max((lo - o) / d_, (hi - o) / d_))
        fan.append(px(ugv[0] + r * math.cos(math.radians(a)), ugv[1] + r * math.sin(math.radians(a))))
    d.polygon(fan, fill=UGV_C + (70,))
    # drone's view: the square of ground it sees looking straight down
    half = uav[2] * math.tan(math.radians(FOV / 2))
    d.rectangle(box_px((uav[0] - half, uav[1] - half, uav[0] + half, uav[1] + half)),
                fill=UAV_C + (22,), outline=UAV_C + (150,), width=S)
    # road already driven
    trail = [start_xy]
    for r in rounds[:idx]:
        trail += r["path"][1:]
    trail += [along(rec["path"], t * k / 20) for k in range(1, 21)] if not intro else []
    if len(trail) > 1:
        d.line([px(*p) for p in trail], fill=UGV_C + (255,), width=3 * S, joint="curve")
    # rings round evidence that has been seen
    for oid, (who, _) in seen.items():
        cx, cy = px(*objects[oid]["position"][:2])
        r = (21 + 2 * math.sin(sec * 5)) * S
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(UAV_C if who == "drone" else UGV_C) + (255,), width=3 * S)
    # the message in flight
    if rec["msg"] and not intro and not done and t < 1:
        (ax, ay), (bx, by) = px(uav[0], uav[1]), px(*ugv)
        d.line([ax, ay, bx, by], fill=MSG_C + (120,), width=S)
        mx, my = ax + (bx - ax) * t, ay + (by - ay) * t
        d.rounded_rectangle([mx - 9 * S, my - 6 * S, mx + 9 * S, my + 6 * S], radius=2 * S, fill=MSG_C + (255,))
        d.line([mx - 9 * S, my - 6 * S, mx, my + S, mx + 9 * S, my - 6 * S], fill=(255, 255, 255, 255), width=S)
    # robots
    cx, cy = px(*ugv)
    d.rounded_rectangle([cx - 8 * S, cy - 8 * S, cx + 8 * S, cy + 8 * S], radius=4 * S, fill=UGV_C + (255,),
                        outline=(255, 255, 255, 255), width=2 * S)
    d.text((cx, cy + 18 * S), "UGV", font=font(11, True), fill=UGV_C, anchor="mm")
    cx, cy = px(uav[0], uav[1])
    for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        ex, ey = cx + sx * 9 * S, cy + sy * 9 * S
        d.line([cx, cy, ex, ey], fill=UAV_C + (255,), width=2 * S)
        d.ellipse([ex - 4 * S, ey - 4 * S, ex + 4 * S, ey + 4 * S], outline=UAV_C + (255,), width=2 * S)
    d.ellipse([cx - 3 * S, cy - 3 * S, cx + 3 * S, cy + 3 * S], fill=UAV_C + (255,))
    d.text((cx - 52 * S, cy), "UAV, %d m up" % uav[2], font=font(11, True), fill=UAV_C, anchor="rm")

    # ---- text panel ----
    x = PANEL_X
    y = write(d, x, 26, "AG-EQA  ·  episode %s  ·  %s" % (ep["episode_id"], ep["question_type"]), font(12.5), GREY)
    y = write(d, x, y + 6, ep["question"], font(20, True))
    y += 6
    for k, option in enumerate(ep["options"]):
        right = done and k == ep["answer"]
        if right:
            d.rounded_rectangle([(x - 8) * S, (y - 3) * S, (x + 512) * S, (y + 21) * S], radius=5 * S, fill=(220, 252, 231))
        mark = "   ✓ correct" if right else ""
        write(d, x, y, "%s. %s%s" % ("ABCD"[k], option, mark), font(15, right), OK_C if right else INK)
        y += 25
    d.line([x * S, (y + 8) * S, (x + 512) * S, (y + 8) * S], fill=LIGHT, width=S)
    y += 22
    title = "Start" if intro else ("Answered in round %d" % rec["n"] if done else "Round %d" % rec["n"])
    d.text((x * S, y * S), title, font=font(25, True), fill=INK)
    d.text(((x + 512) * S, (y + 10) * S), "limit %d rounds" % ep["limits"]["rounds"], font=font(12.5), fill=GREY, anchor="ra")
    y += 44
    cell = ep["start"]["uav"]["cell"]
    uav_text = "Starts at cell %s = (%d, %d), %d m up, camera straight down" % (cell, uav[0], uav[1], uav[2])
    ugv_text = "Starts at road point %d = (%d, %d), camera facing east" % ((ep["start"]["ugv"]["node"],) + start_xy)
    if not intro:
        uav_text, ugv_text = rec["uav_text"], rec["ugv_text"]
    for who, colour, text, robot in (("DRONE (UAV)", UAV_C, uav_text, "drone"),
                                     ("GROUND ROBOT (UGV)", UGV_C, ugv_text, "ground robot")):
        d.rounded_rectangle([x * S, (y + 2) * S, (x + 4) * S, (y + 62) * S], radius=2 * S, fill=colour + (255,))
        write(d, x + 14, y, who, font(11.5, True), colour)
        y2 = write(d, x + 14, y + 19, text, font(15), INK, width=496)
        new = [oid for oid, (w, n) in seen.items() if w == robot and n == rec["n"]]
        if new and not done:
            o = objects[new[0]]
            write(d, x + 14, y2 + 1, "Sees %s: a %s %s" % (o["object_id"], o["colour"], o["type"]), font(13.5, True), colour, width=496)
        y += 92
    d.line([x * S, (y - 6) * S, (x + 512) * S, (y - 6) * S], fill=LIGHT, width=S)
    y = write(d, x, y + 6, "EVIDENCE", font(11.5, True), GREY) + 6
    for item in ep["evidence"]:
        o = objects[item["object_id"]]
        known = item["object_id"] in seen
        fill = PAINT[o["colour"]] if known else (255, 255, 255)
        d.rounded_rectangle([x * S, (y + 1) * S, (x + 26) * S, (y + 17) * S], radius=3 * S, fill=fill, outline=INK, width=S)
        if not known:
            d.text(((x + 13) * S, (y + 9) * S), "?", font=font(12, True), fill=GREY, anchor="mm")
        text = "%s  ·  %s  ·  " % (o["object_id"], item["zone"])
        text += "%s, seen by the %s in round %d" % ((o["colour"],) + seen[item["object_id"]]) if known else "not seen yet"
        write(d, x + 38, y, text, font(13.5), INK if known else GREY)
        y += 27
    sent = 0 if intro else rec["sent"]
    drove = 0 if intro else (rounds[idx - 1]["drove"] if idx else 0) + (rec["drove"] - (rounds[idx - 1]["drove"] if idx else 0)) * t
    y += 8
    write(d, x, y, "Messages: {:,} of {:,} bytes  |  Ground robot path: {:.0f} m".format(sent, ep["limits"]["message_bytes"], drove), font(13.5), INK)
    if done:
        write(d, x, y + 26, "Oracle run: %d rounds, %d m. Neither robot saw both cars." % (len(rounds), rounds[-1]["drove"]), font(13.5, True), OK_C)
    write(d, x, 668, "Schematic replay of a hand-made example. Not simulator footage. "
          "Vehicles are drawn larger than scale; the bridge deck is drawn see-through.", font(11), GREY)
    return img.resize((W, H), Image.LANCZOS)


def main():
    ep = load_lines(ROOT / "episodes" / "example.jsonl")[0]
    town = ep["episode_id"].split("_")[0]
    scene = load_json(ROOT / "scenes" / (ep["scene_id"] + ".json"))
    grid = load_json(ROOT / "maps" / town / "uav_grid.json")
    graph = load_json(ROOT / "maps" / town / "road_graph.json")
    run = load_lines(ROOT / "runs" / (ep["episode_id"] + "_oracle.jsonl"))
    rounds, objects = replay(ep, scene, grid, graph, run)
    print("replay ok: %d rounds, %d m driven, %d message bytes" % (len(rounds), rounds[-1]["drove"], rounds[-1]["sent"]))

    out = ROOT / "media"
    out.mkdir(exist_ok=True)
    mp4, gif = out / "example.mp4", out / "example.gif"
    base = base_map(scene, grid, graph, objects)
    start_xy = rounds[0]["from"]
    frames = int((INTRO + ROUND * len(rounds) + OUTRO) * FPS)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", str(mp4)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for f in range(frames):
            proc.stdin.write(draw_frame(base, ep, objects, rounds, f / FPS, start_xy).tobytes())
        proc.stdin.close()
    if proc.returncode != 0:
        return 1
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-filter_complex",
                    "fps=10,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=none",
                    str(gif)], check=True)
    for path in (mp4, gif):
        print("wrote %s (%.1f s, %d KB)" % (path.relative_to(ROOT), frames / FPS, path.stat().st_size // 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())

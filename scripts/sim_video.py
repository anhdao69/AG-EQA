#!/usr/bin/env python3
"""Turn the frames recorded by sim_run.py into a video.

Usage:  python3 scripts/sim_video.py

Reads   real/runs/<episode_id>/ (camera frames, states.json, block_top.jpg)
Writes  real/media/episode.mp4 and real/media/episode.gif

Layout: the drone's camera (top left), the ground robot's camera (top right),
a top-down photo of the block with both robots marked (bottom left) and what
each robot did this round (bottom right). Needs Pillow and ffmpeg.
"""
import json
import math
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "real"
W, H, S, FPS = 1280, 720, 2, 24
INTRO, ROUND, FADE, OUTRO = 3.0, 2.4, 0.35, 5.0
VIEW_W, VIEW_H, MAP = 640, 360, 360
INK, GREY, LIGHT, WHITE = (31, 41, 55), (107, 114, 128), (229, 231, 235), (255, 255, 255)
UAV_C, UGV_C, OK_C = (124, 58, 237), (13, 148, 136), (22, 163, 74)
PAINT = {"red": (214, 47, 47), "white": (255, 255, 255), "blue": (47, 111, 214)}
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")


def font(size, bold=False):
    try:
        return ImageFont.truetype(str(FONT_DIR / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")), int(size * S))
    except OSError:
        return ImageFont.load_default(int(size * S))


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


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


def write(draw, x, y, text, fnt, fill=INK, width=880):
    for line in wrap(draw, text, fnt, width):
        draw.text((x * S, y * S), line, font=fnt, fill=fill)
        y += fnt.size / S * 1.35
    return y


def describe(action, ep):
    kind = action["type"]
    if kind == "MOVE" and "dir" in action:
        return "Flies %d cell%s %s (%d m)" % (action["cells"], "s" if action["cells"] > 1 else "", action["dir"],
                                                 round(20 * action["cells"] * (1.414 if len(action["dir"]) == 2 else 1)))
    if kind == "MOVE":
        return "Drives to road point %d" % action["node"]
    if kind == "HEIGHT":
        return "Goes %s one level (10 m)" % ("up" if action["levels"] > 0 else "down")
    if kind == "LOOK" and "gimbal" in action:
        return "Tilts its camera %s" % ("straight down" if action["gimbal"] == "nadir" else "forward")
    if kind == "LOOK":
        return "Turns its camera to %d°" % action["yaw"]
    if kind == "SEND":
        return "Sends: “%s”" % action["text"]
    if kind == "ANSWER":
        return "Answers %s: “%s”" % ("ABCD"[action["option"]], ep["options"][action["option"]])
    return "Waits"


def map_px(x, y):
    return ((x / 300.0 * MAP) * S, (VIEW_H + (300.0 - y) / 300.0 * MAP) * S)


def draw_frame(ep, objects, graph, rounds, views, top, sec):
    total = INTRO + ROUND * len(rounds)
    intro, done = sec < INTRO, sec >= total
    idx = min(len(rounds) - 1, max(0, int((sec - INTRO) / ROUND)))
    st = rounds[idx]
    seen_px = views["seen_pixels"]
    img = Image.new("RGB", (W * S, H * S), WHITE)
    d = ImageDraw.Draw(img, "RGBA")

    # ---- the two camera views, cross-faded at the start of each round ----
    into = sec - INTRO - idx * ROUND
    for col, robot in enumerate(("uav", "ugv")):
        pic = views[robot][idx]
        if idx > 0 and 0 <= into < FADE and not done:
            pic = Image.blend(views[robot][idx - 1], pic, into / FADE)
        img.paste(pic, (col * VIEW_W * S, 0))
    d = ImageDraw.Draw(img, "RGBA")
    d.line([VIEW_W * S, 0, VIEW_W * S, VIEW_H * S], fill=WHITE, width=2 * S)
    cell, node = st["uav"]["cell"], st["ugv"]["node"]
    looking = "looking down" if st["uav"]["gimbal"] == "nadir" else "looking forward, facing %d°" % st["uav"]["yaw"]
    labels = (("DRONE (UAV)  ·  cell %s, %d m up, %s" % (cell, st["uav"]["xyz"][2], looking), UAV_C),
              ("GROUND ROBOT (UGV)  ·  road point %d, facing %d°" % (node, st["ugv"]["yaw"]), UGV_C))
    for col, (text, colour) in enumerate(labels):
        x = col * VIEW_W + 10
        wid = d.textlength(text, font=font(12, True)) / S
        d.rounded_rectangle([x * S, 10 * S, (x + wid + 16) * S, 34 * S], radius=5 * S, fill=colour + (235,))
        d.text(((x + 8) * S, 14.5 * S), text, font=font(12, True), fill=WHITE)
        robot = ("uav", "ugv")[col]
        hit = [o for o, p in st["pixels"][robot].items() if p >= seen_px]
        if hit and not intro:
            o = objects[hit[0]]
            note = "sees %s: a %s %s (%d pixels)" % (hit[0], o["colour"], o["type"], st["pixels"][robot][hit[0]])
            wid = d.textlength(note, font=font(12, True)) / S
            d.rounded_rectangle([x * S, 40 * S, (x + wid + 16) * S, 64 * S], radius=5 * S, fill=(0, 0, 0, 190))
            d.text(((x + 8) * S, 44.5 * S), note, font=font(12, True), fill=WHITE)
            d.rectangle([col * VIEW_W * S, 0, (col + 1) * VIEW_W * S - 1, VIEW_H * S - 1], outline=colour + (255,), width=4 * S)

    # ---- top-down map ----
    img.paste(top, (0, VIEW_H * S))
    d = ImageDraw.Draw(img, "RGBA")
    xy = {n["id"]: (n["x"], n["y"]) for n in graph["nodes"]}
    for a, b in graph["edges"]:
        d.line([map_px(*xy[a]), map_px(*xy[b])], fill=(255, 255, 255, 110), width=S)
    trail = [map_px(*r["ugv"]["xy"]) for r in rounds[:idx + 1]]
    if len(trail) > 1:
        d.line(trail, fill=UGV_C + (255,), width=3 * S, joint="curve")
    trail = [map_px(*r["uav"]["xyz"][:2]) for r in rounds[:idx + 1]]
    if len(trail) > 1:
        d.line(trail, fill=UAV_C + (255,), width=3 * S, joint="curve")
    known = {}
    for r in rounds[:idx + 1]:
        for robot in ("uav", "ugv"):
            for oid, p in r["pixels"][robot].items():
                if p >= seen_px:
                    known.setdefault(oid, (robot, r["round"]))
    if intro:
        known = {}
    for item in ep["evidence"]:
        o = objects[item["object_id"]]
        cx, cy = map_px(*o["position"][:2])
        if item["object_id"] in known:
            r = (9 + 1.5 * math.sin(sec * 5)) * S
            colour = UAV_C if known[item["object_id"]][0] == "uav" else UGV_C
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=colour + (255,), width=3 * S)
        d.ellipse([cx - 4 * S, cy - 4 * S, cx + 4 * S, cy + 4 * S], fill=PAINT[o["colour"]], outline=INK, width=S)
    cx, cy = map_px(*st["ugv"]["xy"])
    a = math.radians(st["ugv"]["yaw"])
    d.line([cx, cy, cx + 16 * S * math.cos(a), cy - 16 * S * math.sin(a)], fill=UGV_C + (255,), width=3 * S)
    d.rounded_rectangle([cx - 7 * S, cy - 7 * S, cx + 7 * S, cy + 7 * S], radius=3 * S, fill=UGV_C + (255,), outline=WHITE, width=2 * S)
    cx, cy = map_px(*st["uav"]["xyz"][:2])
    for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        d.line([cx, cy, cx + sx * 8 * S, cy + sy * 8 * S], fill=UAV_C + (255,), width=2 * S)
        d.ellipse([cx + sx * 8 * S - 4 * S, cy + sy * 8 * S - 4 * S, cx + sx * 8 * S + 4 * S, cy + sy * 8 * S + 4 * S],
                  fill=WHITE, outline=UAV_C + (255,), width=2 * S)
    d.rounded_rectangle([6 * S, (H - 26) * S, 196 * S, (H - 6) * S], radius=4 * S, fill=(0, 0, 0, 170))
    d.text((12 * S, (H - 22.5) * S), "Block seen from above, north up", font=font(10.5), fill=WHITE)

    # ---- text panel ----
    x, y = MAP + 22, VIEW_H + 12
    y = write(d, x, y, "AG-EQA  ·  %s  ·  recorded in CARLA-Air, %s" % (ep["episode_id"], "Town03"), font(11.5), GREY)
    y = write(d, x, y + 3, ep["question"], font(17, True))
    y += 3
    for k, option in enumerate(ep["options"]):
        right = done and k == ep["answer"]
        if right:
            d.rounded_rectangle([(x - 6) * S, (y - 2) * S, (W - 16) * S, (y + 18) * S], radius=4 * S, fill=(220, 252, 231))
        d.text((x * S, y * S), "%s. %s%s" % ("ABCD"[k], option, "  ✓ correct" if right else ""),
               font=font(13, right), fill=OK_C if right else INK)
        y += 20
    d.line([x * S, (y + 5) * S, (W - 16) * S, (y + 5) * S], fill=LIGHT, width=S)
    y += 13
    title = "Start" if intro else ("Answered in round %d" % st["round"] if done else "Round %d" % st["round"])
    d.text((x * S, y * S), title, font=font(20, True), fill=INK)
    stats = "messages %d of %s bytes  ·  drone %d m  ·  ground robot %d m" % (
        0 if intro else st["message_bytes"] + sum(len(a.get("text", "").encode()) for a in st["actions"].values()),
        format(ep["limits"]["message_bytes"], ","), 0 if intro else round(st["uav_path_m"]), 0 if intro else round(st["ugv_path_m"]))
    d.text(((W - 16) * S, (y + 8) * S), stats, font=font(11.5), fill=GREY, anchor="ra")
    y += 34
    texts = ("Starts at cell %s, camera straight down" % cell, "Starts at road point %d, camera facing east" % node)
    if not intro:
        texts = tuple(("Gets the message. " if st["got_message"] == robot else "") + describe(st["actions"][robot], ep) for robot in ("uav", "ugv"))
    for (who, colour), text in zip((("DRONE", UAV_C), ("GROUND ROBOT", UGV_C)), texts):
        d.rounded_rectangle([x * S, (y + 1) * S, (x + 4) * S, (y + 36) * S], radius=2 * S, fill=colour + (255,))
        d.text(((x + 12) * S, y * S), who, font=font(10.5, True), fill=colour)
        write(d, x + 12, y + 15, text, font(13), INK, width=860)
        y += 50
    for item in ep["evidence"]:
        o = objects[item["object_id"]]
        got = item["object_id"] in known
        d.rounded_rectangle([x * S, (y + 1) * S, (x + 22) * S, (y + 15) * S], radius=3 * S,
                            fill=PAINT[o["colour"]] if got else WHITE, outline=INK, width=S)
        text = "%s  ·  %s  ·  " % (item["object_id"], item["zone"])
        if got:
            who = "drone" if known[item["object_id"]][0] == "uav" else "ground robot"
            text += "%s, seen by the %s in round %d" % (o["colour"], who, known[item["object_id"]][1])
        else:
            text += "not seen yet"
        d.text(((x + 32) * S, y * S), text, font=font(12), fill=INK if got else GREY)
        y += 21
    return img.resize((W, H), Image.LANCZOS)


def main():
    ep = json.loads((REAL / "episodes" / "town03.jsonl").read_text().splitlines()[0])
    town = ep["episode_id"].split("_")[0]
    run = REAL / "runs" / ep["episode_id"]
    states = load_json(run / "states.json")
    rounds = states["rounds"]
    objects = {o["object_id"]: o for o in load_json(REAL / "scenes" / (ep["scene_id"] + ".json"))["objects"]}
    graph = load_json(REAL / "maps" / town / "road_graph.json")
    views = {"seen_pixels": states["seen_pixels"]}
    for robot in ("uav", "ugv"):
        views[robot] = [Image.open(run / ("r%02d_%s.jpg" % (r["round"], robot))).convert("RGB").resize((VIEW_W * S, VIEW_H * S), Image.LANCZOS)
                        for r in rounds]
    top = Image.open(run / "block_top.jpg").convert("RGB").resize((MAP * S, MAP * S), Image.LANCZOS)
    out = REAL / "media"
    out.mkdir(exist_ok=True)
    mp4, gif = out / "episode.mp4", out / "episode.gif"
    frames = int((INTRO + ROUND * len(rounds) + OUTRO) * FPS)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart", str(mp4)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for f in range(frames):
            proc.stdin.write(draw_frame(ep, objects, graph, rounds, views, top, f / FPS).tobytes())
        proc.stdin.close()
    if proc.returncode != 0:
        return 1
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-filter_complex",
                    "fps=5,scale=800:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer:bayer_scale=4",
                    str(gif)], check=True)
    for path in (mp4, gif):
        print("wrote %s (%.1f s, %d KB)" % (path.relative_to(ROOT), frames / FPS, path.stat().st_size // 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())

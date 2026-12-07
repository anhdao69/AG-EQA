# How to make an AG-EQA data point by hand

Part 1 (steps 1 to 13) rebuilds the hand-made example in this repository
from an empty folder. At the end you will have the same seven data files, a
passing validator, and the replay video. No simulator is needed.

[Part 2](#part-2-a-real-data-point-in-carla-air) makes a real data point in
the CARLA-Air simulator: real maps, a measured certificate and a recorded
run.

Read the [README](../README.md) first for what a data point is. This page is
about how to make one and exactly what each file must look like.

**Contents**

1. [What you need](#1-what-you-need)
2. [Rules that apply to every file](#2-rules-that-apply-to-every-file)
3. [Design the question](#3-design-the-question)
4. [Draw the block](#4-draw-the-block)
5. [Write the scene file](#5-write-the-scene-file)
6. [Write the drone grid](#6-write-the-drone-grid)
7. [Write the road graph](#7-write-the-road-graph)
8. [Prove that each robot sees only half](#8-prove-that-each-robot-sees-only-half)
9. [Write the episode line](#9-write-the-episode-line)
10. [Write the oracle run and fill in `reference`](#10-write-the-oracle-run-and-fill-in-reference)
11. [Validate](#11-validate)
12. [Render the video](#12-render-the-video)
13. [Checklist](#13-checklist)

## 1. What you need

| Tool | Needed for | Check |
| --- | --- | --- |
| Python 3.8 or newer | Everything | `python3 --version` |
| `jsonschema` (optional) | Rule 1 of the validator; a built-in checker is used without it | `python3 -c "import jsonschema"` |
| Pillow | The video only | `python3 -c "import PIL"` |
| ffmpeg | The video only | `ffmpeg -version` |

Install the optional parts with `pip install jsonschema pillow` and your
system's ffmpeg package.

## 2. Rules that apply to every file

**Folder layout**

```
episodes/example.jsonl            the question: one JSON object per line
scenes/<scene_id>.json            the objects in the scene
maps/<town>/uav_grid.json         where the drone may stand
maps/<town>/road_graph.json       where the ground robot may stand
runs/<episode_id>_oracle.jsonl    the reference run, one round per line
schema/episode.schema.json        the formal definition of an episode line
scripts/validate.py               the checker
scripts/make_video.py             the video renderer
media/example.mp4, example.gif    the rendered video
```

**Ids**

| Thing | Format | Example |
| --- | --- | --- |
| Town | `town` + 2 digits, lower case | `town03` |
| Episode | town + `_` + 6 digits | `town03_000142` |
| Scene | town + `_s` + 4 digits | `town03_s0142` |
| Object | type + `_` + number or letter | `car_031`, `wall_n` |
| Road point | an integer | `17` |
| Drone cell | `[i, j, k]` | `[7, 4, 2]` |

The town is always the first part of the id, and file names are built from
ids: the scene `town03_s0142` lives in `scenes/town03_s0142.json` and its maps
in `maps/town03/`. Never use a hash as a key.

**Units and axes**

- Every length is in metres. Every angle is in degrees.
- The block is 300 × 300 m. The origin (0, 0) is its south-west corner.
- x grows to the east, y grows to the north, z is height above the ground.
- Yaw 0 faces east and yaw 90 faces north. Yaw is always a multiple of 45,
  from 0 to 315.

**JSON style**

- `.json` files use 2-space indentation. Short items, such as one object of a
  list, may sit on one line.
- `.jsonl` files hold one complete JSON object per line, with no line breaks
  inside it.
- British spelling for `colour`.

## 3. Design the question

A question is valid only if it needs both robots. Design it backwards from
that rule.

1. **Pick two hiding places of different kinds.** One must hide an object
   from the street but not from the sky (zone `hidden_from_street`: a walled
   yard, a roof). The other must hide an object from the sky but not from the
   street (zone `covered`: under a bridge, in a tunnel, under an awning).
2. **Put one piece of evidence in each.** Here it is a red car in the yard
   and a white car under the bridge.
3. **Ask something that needs both pieces.** "Is the car under the bridge the
   same colour as the car in the walled yard?"
4. **Write four options so that half the evidence leads to a wrong one.** The
   correct option is "No". A drone that never hears about the bridge car may
   pick "There is no car under the bridge". A team that guesses from one car
   picks "Yes".
5. **Add two or three distractors in the open.** They should look like the
   evidence. Here a red car is parked in the open near the bridge, so a drone
   that takes it for "the bridge car" answers "Yes" and is wrong.

Pick the question type from this list:

| `question_type` | Meaning |
| --- | --- |
| `find_inspect` | Find a thing, then inspect a detail of it |
| `count` | Count things across both views |
| `compare` | Compare two places (used here) |
| `spatial` | A spatial relation between things |
| `route` | Whether a route is open or blocked |
| `verify` | Pick the right one among look-alikes |

## 4. Draw the block

Before writing any JSON, draw the block on squared paper, one square per
10 m. Decide the footprint and height of every structure and write them in a
table. This table is the single source for every later step.

| Object | Footprint (m) | Height |
| --- | --- | --- |
| `building_01` | x 110–170, y 95–125 | 45 m |
| Yard walls | a ring around x 125–155, y 65–95 | 3 m |
| `bridge_01` (deck) | x 175–265, y 150–210 | underside 4 m up |
| `support_w`, `support_e` | x 175–215 and x 225–265, y 150–210 | solid to the deck |

Then place the two evidence objects, the distractors and the roads. Tips:

- Put structures and cars on round numbers. It makes the hand checks easy.
- Keep roads at least 10 m from walls and buildings.
- Give the ground robot at least one road point that looks straight at the
  covered object, and keep every road point outside the yard.
- Decide the two start positions last. The drone starts on a free grid cell,
  the ground robot on a road point.

The finished drawing is the sketch in the README.

## 5. Write the scene file

File: `scenes/town03_s0142.json`.

```json
{
  "scene_id": "town03_s0142",
  "objects": [
    {"object_id": "car_031", "type": "car", "colour": "red", "position": [140, 80, 0], "zone": "hidden_from_street"},
    {"object_id": "car_052", "type": "car", "colour": "white", "position": [220, 180, 0], "zone": "covered"},
    {"object_id": "wall_n", "type": "wall", "colour": "brown", "position": [140, 95, 0], "zone": "open"}
  ]
}
```

| Field | Type | Meaning |
| --- | --- | --- |
| `scene_id` | string | Same as the file name without `.json` |
| `objects` | list | Every object in the scene |
| `object_id` | string | Unique inside the scene |
| `type` | string | `car`, `van`, `building`, `wall`, `bridge`, `bridge_support` |
| `colour` | string | A plain colour word |
| `position` | `[x, y, z]` | Centre of the object's base, in metres |
| `zone` | string | `open`, `covered` or `hidden_from_street` |

List, in this order:

1. The evidence objects.
2. The distractors (two or three, zone `open`).
3. The structures that do the hiding: the building, each wall, the bridge
   deck and its supports. Their zone is `open`, because they themselves are
   visible to everyone.

For a structure, `position` is the centre of its footprint. The bridge deck
has z = 4 because its base, the underside, is 4 m above the road. The scene
file has no size field, so sizes stay in the table from step 4.

## 6. Write the drone grid

File: `maps/town03/uav_grid.json`.

```json
{
  "size": [16, 16, 6],
  "spacing_m": 20,
  "floor_m": 30,
  "level_step_m": 10,
  "blocked": [
    [6, 5, 0],
    [7, 5, 0]
  ]
}
```

| Field | Meaning |
| --- | --- |
| `size` | Number of cells along i, j and k |
| `spacing_m` | Distance between neighbouring cells in x and y |
| `floor_m` | Height of level k = 0 |
| `level_step_m` | Height between levels |
| `blocked` | Cells the drone may not enter because they are inside a building |

A cell `[i, j, k]` is the point

```
x = spacing_m × i        y = spacing_m × j        z = floor_m + level_step_m × k
```

**How to fill `blocked`.** For each building, list the cells whose point is
inside it:

1. Take the grid values of x that fall inside the footprint. For
   `building_01`, x 110–170 holds 120, 140, 160, so i = 6, 7, 8.
2. Do the same for y. y 95–125 holds 100, 120, so j = 5, 6.
3. Take the levels below the roof. The roof is at 45 m, and the levels are
   30, 40, 50, …, so 30 and 40 are inside: k = 0, 1.
4. Write every combination: 3 × 2 × 2 = 12 cells.

Walls and the bridge are far below 30 m, so they block no cells.

## 7. Write the road graph

File: `maps/town03/road_graph.json`.

```json
{
  "nodes": [
    {"id": 0, "x": 60, "y": 40},
    {"id": 1, "x": 70, "y": 40}
  ],
  "edges": [
    [0, 1]
  ]
}
```

| Field | Meaning |
| --- | --- |
| `nodes` | The road points, each with a unique integer `id` and a position |
| `edges` | Pairs of ids that are joined by road. Each pair is listed once and works in both directions |

Rules:

- Neighbouring points are 10 m apart in the hand-made example. In a real
  graph they are about 10 m apart (see step 16).
- Number the points along each road in order, so the ids read like a route.
- A point with three or more edges is a junction.
- No point may be inside a structure or inside the yard.

The example has 30 points on four stretches of road:

| Ids | Where |
| --- | --- |
| 0–14 | West to east along y = 40, from x = 60 to x = 200 |
| 15–23 | South to north along x = 180, from y = 50 to y = 130 (joins the first road at point 12) |
| 24–27 | West to east along y = 130, from x = 190 to x = 220 |
| 28–29 | North along x = 220 to the mouth of the bridge at y = 150 |

## 8. Prove that each robot sees only half

In the full benchmark the simulator will do this for every drone cell and
every road point. By hand, you argue four things. Write each argument down;
the README keeps them.

**A. The drone sees the yard object.** Find one free cell with a clear line
down to it. Here the start cell `[7, 4, 2]` is straight above the car.

**B. The ground robot does not see the yard object.** The walls must be
higher than the camera (3 m against 1.5 m), the ground flat, the ring closed,
and no road point inside.

**C. The ground robot sees the covered object.** Find one road point with a
straight, unblocked line to it. Here point 27 at (220, 130) looks north up
the road under the bridge to the car at (220, 180).

**D. The drone does not see the covered object.** This is the check that
fails most often, because a drone far away looks under a roof at a shallow
angle. Work it out for every open side of the cover:

```
c = clear height under the cover                      (4 m)
d = distance from the object's nearest edge
    to the opening                                    (27.75 m)
D = distance from that same edge to the block edge,
    in the same direction                             (177.75 m)

height of the steepest sightline at the block edge = c × D / d
```

If that height is below the drone floor, no cell in that direction sees the
object. For the south opening: 4 × 177.75 / 27.75 = 25.6 m, below 30 m. For
the north opening: 4 × 117.75 / 27.75 = 17.0 m.

If the result is above the floor, the hiding place is not valid. Fix it by
making the cover wider (larger d), lower (smaller c), or by closing its
sides. The first draft of this example used a 40 m deck and failed:
4 × 177.75 / 17.75 = 40 m. Widening the deck to 60 m and closing the sides
with solid supports fixed it.

Now fill in two parts of the episode from what you proved:

- `visible_to` for each evidence item: `["uav"]` for the yard car (A and B),
  `["ugv"]` for the bridge car (C and D).
- `certificate`:

| Field | Set it to | Because |
| --- | --- | --- |
| `uav_alone` | `false` | The drone cannot see every evidence item (D) |
| `ugv_alone` | `false` | The ground robot cannot see every evidence item (B) |
| `blind_guess` | `false` | The answer cannot be worked out from the question text alone |
| `team_oracle` | `true` | Every evidence item is seen by at least one robot (A and C) |

A question is kept only with exactly these four values.

## 9. Write the episode line

File: `episodes/example.jsonl`, one line. Shown here spread out for reading:

```json
{
  "episode_id": "town03_000142",
  "scene_id": "town03_s0142",
  "question_type": "compare",
  "question": "Is the car under the bridge the same colour as the car in the walled yard?",
  "options": ["Yes", "No", "There is no car under the bridge", "There is no car in the yard"],
  "answer": 1,
  "start": {
    "uav": {"cell": [7, 4, 2], "yaw": 90, "gimbal": "nadir"},
    "ugv": {"node": 17, "yaw": 0}
  },
  "limits": {"rounds": 60, "message_bytes": 16000, "uav_floor_m": 30},
  "evidence": [
    {"object_id": "car_031", "zone": "hidden_from_street", "visible_to": ["uav"]},
    {"object_id": "car_052", "zone": "covered", "visible_to": ["ugv"]}
  ],
  "certificate": {"uav_alone": false, "ugv_alone": false, "blind_guess": false, "team_oracle": true},
  "reference": {"oracle_rounds": 7, "oracle_path_m": 100}
}
```

| Field | Type | Allowed values |
| --- | --- | --- |
| `episode_id` | string | `townNN_NNNNNN` |
| `scene_id` | string | `townNN_sNNNN`; the file must exist in `scenes/` |
| `question_type` | string | One of the six types in step 3 |
| `question` | string | Not empty |
| `options` | list of 4 strings | All different |
| `answer` | integer | 0 to 3: the position of the correct option, counting from 0 |
| `start.uav.cell` | `[i, j, k]` | Inside the grid, not blocked, at or above `uav_floor_m` |
| `start.uav.yaw` | integer | 0, 45, 90, …, 315 |
| `start.uav.gimbal` | string | `nadir` (straight down) or `oblique` (forward) |
| `start.ugv.node` | integer | An id from the road graph |
| `start.ugv.yaw` | integer | 0, 45, 90, …, 315 |
| `limits.rounds` | integer | 60 in the standard setting |
| `limits.message_bytes` | integer | 16000 in the standard setting |
| `limits.uav_floor_m` | integer | 30 in the standard setting |
| `evidence` | list, 2 or more | One entry per object the answer depends on |
| `evidence[].object_id` | string | An id from the scene file |
| `evidence[].zone` | string | Must equal the object's zone in the scene file |
| `evidence[].visible_to` | list | `["uav"]`, `["ugv"]` or both |
| `certificate` | 4 booleans | From step 8 |
| `reference.oracle_rounds` | integer | From step 10 |
| `reference.oracle_path_m` | number | From step 10 |

No other fields are allowed; the schema rejects them.

**Getting it onto one line.** Write the spread-out version to a scratch file,
then let Python pack it:

```
python3 -c "import json,sys; print(json.dumps(json.load(open(sys.argv[1])), separators=(',', ':')))" draft.json > episodes/example.jsonl
```

The line must stay under 2 KB. The example is 708 bytes.

## 10. Write the oracle run and fill in `reference`

The oracle is a scripted team that already knows where the evidence is. Its
run gives the two `reference` numbers, and it is what the video replays. Plan
it as short as you can, but call it a reference run, not the best possible
run, unless you have searched every alternative.

**The rules of a round** (from the proposal, plus the assumptions listed in
the README):

- Each robot gets one image, then picks one action. Both actions happen at
  the same time.
- A message sent in one round is read at the start of the next.
- The ground robot moves at most 30 m along the road per round.
- A turn is 45°. Moving does not turn the camera.
- A robot sees an object only when it faces it and nothing is in the way.
- The game ends when a robot answers.

**Plan the run.**

1. Find the shortest route for each robot to a place where it sees its
   evidence. The drone is already there. The ground robot drives 17 → 23 → 27:
   10 steps of 10 m.
2. Cut the route into moves of at most 30 m: 17 → 20 → 23 → 26 → 27. That is
   4 rounds.
3. Add the turns. The camera starts at yaw 0 and must face north (90): 2
   rounds.
4. Add one round for the answer, given by the robot that knows both halves.
   The drone's message arrives in round 2, so the ground robot knows both
   once it sees the white car.

**Write it down.** File: `runs/town03_000142_oracle.jsonl`, one round per
line:

```json
{"round":1,"uav":{"type":"SEND","text":"Yard car at (140, 80) is red. Look under the bridge at (220, 180)."},"ugv":{"type":"MOVE","node":20}}
{"round":2,"uav":{"type":"WAIT"},"ugv":{"type":"MOVE","node":23}}
{"round":7,"uav":{"type":"WAIT"},"ugv":{"type":"ANSWER","option":1}}
```

| Action | Format | Meaning |
| --- | --- | --- |
| Move (ground) | `{"type": "MOVE", "node": 20}` | Drive to that road point, at most 30 m away |
| Look | `{"type": "LOOK", "yaw": 45}` | Turn the camera to that yaw, 45° from the current one |
| Send | `{"type": "SEND", "text": "..."}` | Send text to the other robot; its bytes count against the limit |
| Answer | `{"type": "ANSWER", "option": 1}` | Pick an option; ends the game |
| Wait | `{"type": "WAIT"}` | Do nothing |

This run-log format was made up for this example; the proposal fixes only the
drone's move action, `{"type": "MOVE", "dir": "NE", "cells": 2}`.

**Fill in `reference`.**

- `oracle_rounds` = the number of lines in the run = 7
- `oracle_path_m` = metres travelled by both robots = 0 + 100 = 100

`scripts/make_video.py` replays the run before drawing and stops with an
error if a move is longer than 30 m, a turn is not 45°, the answer is wrong,
the team answers without having seen all the evidence, or the totals differ
from `reference`.

## 11. Validate

```
python3 scripts/validate.py
```

| Rule | What it checks | Usual cause of a FAIL |
| --- | --- | --- |
| 1 | The line is JSON and matches the schema | A misspelt or extra field, a yaw that is not a multiple of 45, a line break inside the object |
| 2 | `answer` points at an existing option | Counting from 1 instead of 0 |
| 3 | The drone start cell is inside the grid, not blocked, and at or above the floor | Starting inside the building at k = 0 or 1 |
| 4 | The ground start point is in the road graph | A typo in the id |
| 5 | Every evidence object is in the scene file with the same zone | Changing the zone in one file only |
| 6 | At least one evidence item is drone-only and one is ground-only | Marking an item as visible to both |
| 7 | The certificate follows from the `visible_to` lists | Leaving a certificate value from an older draft |
| 8 | The line is under 2 KB | A very long question or option |
| 9 | `reference` equals the rounds and metres of the run file | Changing the run without updating `reference` |
| 10 | `visible_to` equals the measured counts in `certificates/` | Editing `visible_to` by hand after a rebuild |

The exit code is 0 only if no rule fails, so the script can guard a commit:
`python3 scripts/validate.py && git commit ...`.

The validator checks that the files agree with each other. It does not check
geometry. Step 8 is still your job.

## 12. Render the video

```
python3 scripts/make_video.py
```

Output:

```
replay ok: 7 rounds, 100 m driven, 66 message bytes
wrote media/example.mp4 (26.2 s, 423 KB)
wrote media/example.gif (26.2 s, 725 KB)
```

The video is a top-down diagram drawn from the data files. It is not camera
footage. How it is made:

1. **Replay.** The run is stepped through round by round, with the checks
   listed in step 10. At the start of each round the script works out what
   each robot sees.
2. **Base map.** Roads, structures, vehicles and the drone grid are drawn
   once with Pillow, at twice the final size so edges come out smooth.
3. **Frames.** For each of the 628 frames the script copies the base map and
   adds the moving parts, then the text panel, and shrinks the picture to
   1280 × 720.
4. **Encoding.** Raw frames are piped to ffmpeg, which writes an H.264 MP4
   at 24 frames per second. A second ffmpeg call turns the MP4 into a
   960-pixel GIF at 10 frames per second for the README.

What the moving parts mean:

| Drawing | Meaning |
| --- | --- |
| Purple square | The ground the drone sees looking straight down (a 90° lens at 50 m covers 100 × 100 m) |
| Teal fan | What the ground robot's camera sees. It is cut off by walls, the building and the bridge supports |
| Teal line | The road the ground robot has driven |
| Orange envelope | A message in flight |
| Pulsing ring | Evidence that a robot has now seen |

Settings at the top of `scripts/make_video.py`:

| Name | Meaning |
| --- | --- |
| `W`, `H`, `FPS` | Picture size and frame rate |
| `INTRO`, `ROUND`, `ANIM`, `OUTRO` | Seconds for the opening, each round, the motion inside a round, and the ending |
| `X0`, `Y0`, `SPAN` | Which part of the block is shown |
| `BOXES` | Structure footprints, copied from the table in step 4 |
| `FOV`, `UGV_RANGE` | Camera angle and how far the fan is drawn |

If you change the scene, update `BOXES` and the label positions in
`base_map()` to match, because the scene file holds no sizes.

## 13. Checklist

Before you commit a new data point:

- [ ] Two evidence objects, one in a `hidden_from_street` place and one in a
      `covered` place
- [ ] Every wrong option is what a team with half the evidence would pick
- [ ] Two or three look-alike distractors in the open
- [ ] Structure sizes written down in a table
- [ ] Blocked drone cells listed for every building taller than 30 m
- [ ] Start cell free, start road point in the graph
- [ ] The four visibility arguments A to D written down, with numbers for D
- [ ] `visible_to`, `zone` and `certificate` agree with those arguments
- [ ] Oracle run written, `reference` equal to its totals
- [ ] `python3 scripts/validate.py` prints `0 failed`
- [ ] `python3 scripts/make_video.py` prints `replay ok`
- [ ] A note that the data point is hand-made, if it is

# Part 2: a real data point in CARLA-Air

Part 1 used a scene drawn on paper. Here the scene is the real Town03 map, and
the simulator does the work that was done by hand: it finds the blocked cells,
the road points and, above all, which robot can see which object.

## 14. Install and start the simulator

You need Linux, an NVIDIA GPU with Vulkan, about 25 GB of disk, `curl`,
`unzip` and [uv](https://docs.astral.sh/uv/). No screen is needed.

```
bash scripts/sim_setup.sh install
bash scripts/sim_setup.sh start
```

`install` does four things:

1. Downloads CARLA-Air v0.1.7 (6.8 GB) from Hugging Face and unpacks it
   (18 GB) into `~/ag-eqa-sim`. Set `AGEQA_SIM_DIR` to use another folder.
2. Makes a Python 3.10 environment in `~/ag-eqa-sim/venv`.
3. Puts CARLA-Air's own `carla` module into it. The `carla` package on PyPI
   does not match this simulator, and the module only exists for Python 3.10.
4. Copies the AirSim settings file to `~/Documents/AirSim/settings.json`,
   the one place the simulator looks for it.

`start` runs the simulator with no window (`-RenderOffScreen`) and then loads
Town03. Set `AGEQA_GPU=1` to use the second graphics card.

Things that went wrong while setting this up, and the fix:

| Problem | Fix |
| --- | --- |
| The simulator opens Town10HD whatever map is named on the command line | Load the map through the API. `sim_setup.sh start` does this |
| `import carla` fails with `libboost_python310.so` not found | The module inside the zip needs system Boost. Use the module from the CARLA-Air GitHub repository, as `install` does |
| `pip install airsim` fails while building | Install `numpy` and `msgpack-rpc-python` first, then `airsim` with `--no-build-isolation` |
| A script hangs after an error | The simulator was left in synchronous mode. Restart it with `stop` and `start` |
| "Version mismatch" warning from the client | Harmless with this module |

All later Python commands use the environment's interpreter:
`~/ag-eqa-sim/venv/bin/python`.

## 15. Choose the block and the two hiding places

Look at the town before you write anything. A top-down picture from 230 m
shows all of Town03; street-level pictures show what a place really looks
like. Then choose:

- **A covered place.** Town03 has a road tunnel on its east side. A ray cast
  straight down onto each road point shows which ones have a roof.
- **A place hidden from the street.** A building in the north-west has a
  closed courtyard.
- **A 300 x 300 m block that holds both.** It is fixed by one corner, written
  in `FRAME` at the top of `scripts/sim_build.py` and saved to
  `real/maps/town03/frame.json`:

```json
{"carla_map": "Town03", "carla_x_of_origin": -60.0, "carla_y_of_origin": 75.0}
```

CARLA's y axis points south and its yaw turns clockwise. Block coordinates
keep the convention of part 1, so:

```
block x = carla x - carla_x_of_origin
block y = carla_y_of_origin - carla y
block yaw = -carla yaw
```

Two lessons from choosing the places:

- **Put the covered object round a bend.** A car 30 m inside a straight
  tunnel can be seen by a drone far down the road. The example car is 60 m
  in, where the tunnel curves.
- **Check courtyards for gaps.** This courtyard has a narrow passage on
  its north side. The car is placed where no line through the passage reaches it.

Write the objects into `SCENE` in `scripts/sim_build.py`, in block
coordinates. Vehicles in the `open` zone are moved to the nearest kerb
automatically.

## 16. Build the maps, the scene and the certificate

```
~/ag-eqa-sim/venv/bin/python scripts/sim_build.py
```

```
grid: 7 blocked cells, 1529 free, tallest roof 45 m
roads: 245 points, 261 edges
car_001 outside the block (60 m band): {'road_points_tested': 865, 'road_points_seeing_it': 0}
car_001: seen from 591 of 1529 drone cells and 0 of 245 road points -> ['uav']
car_002 outside the block (60 m band): {'drone_cells_tested': 1368, 'drone_cells_seeing_it': 0}
car_002: seen from 0 of 1529 drone cells and 32 of 245 road points -> ['ugv']
certificate: {'uav_alone': False, 'ugv_alone': False, 'blind_guess': False, 'team_oracle': True}
question is VALID: it needs both robots
```

What each step does:

1. **Drone grid.** One ray is cast straight down each of the 256 grid
   columns. A cell is blocked if it is less than 3 m above whatever the ray
   hits first.
2. **Road graph.** Points are picked from CARLA's lane centre lines so that
   no two are closer than 9.5 m. One point then stands for every lane of the
   road at that place. Two points are joined if driving on from one, along
   any lane, passes within 5 m of the other inside 18 m. Edges therefore
   vary in length: 9.5 to 21.3 m here, 11.3 m on average.
3. **Scene.** Old vehicles are removed, ground heights are measured, and the
   vehicles are spawned with physics switched off so nothing moves.
4. **Certificate.** For each evidence object, a camera is placed on every
   free drone cell and every road point and aimed straight at the object
   through a 20-degree lens. The picture is an instance-segmentation image,
   in which every object has its own colour. It is rendered with the object
   and without it; the object is seen if at least 5 pixels are its colour in
   the first picture and not in the second.
5. **Outside the block.** The same test is repeated in a 60 m band around
   the block, for the robot that must not see each object. This shows the
   result does not depend on where the block edge was drawn.
6. **Files.** The maps, the scene, the measurements and the episode line are
   written under `real/`.

The certificate then follows from the counts:

| Field | Rule |
| --- | --- |
| `visible_to` has `uav` | At least one drone cell sees the object |
| `visible_to` has `ugv` | At least one road point sees the object |
| `uav_alone` | True if the drone sees every evidence object |
| `ugv_alone` | True if the ground robot sees every evidence object |
| `team_oracle` | True if every evidence object is seen by someone |
| `blind_guess` | Written as false. It needs an AI model and is not tested here |

If the script ends with "is NOT valid", move the objects and build again.

**A mistake to avoid.** Remove old vehicles before measuring anything. An
early version measured the ground height with the previous run's car still
in place, so each rebuild put the new car on the old one's roof. After five
builds the "courtyard" car stood at roof level and was visible from the
street. The sign was a count that changed between identical builds. Build
twice and compare the counts.

## 17. Record the run

```
~/ag-eqa-sim/venv/bin/python scripts/sim_run.py
```

The script works in three steps.

**Measure.** For each robot it lists every state from which its evidence
object could be inside the picture: for the drone a cell, a direction and a
camera tilt; for the ground robot a road point and a direction. Each state is
rendered with the robot's real camera, and those where the object covers at
least 150 pixels are kept (761 drone states and 41 ground states here). They
are saved in `real/runs/<episode_id>/views.json`.

**Search.** A search over all legal actions finds, for each robot, the least
distance to reach a "seeing" state in exactly n actions. A team can answer in
R rounds if one robot reaches its state in R - 2 actions (it then sends, and
the message arrives a round later) and the other in R - 1 actions (it then
answers). The script takes the smallest R, tries both choices of who tells
whom, and among those takes the least total distance. The result is the
shortest possible run, not just a good one.

```
drone: 1168 candidate states rendered, 761 see car_001
ground robot: 137 candidate states rendered, 41 see car_002
shortest run: 10 rounds, 215.8 m; the drone tells, the other answers
```

**Play.** The plan is played round by round under the rules of step 10. At
the start of each round the script:

1. places a 1280 x 720, 90-degree camera at each robot's position and saves
   both pictures;
2. measures how many pixels of each evidence object are in each picture,
   with the same with-and-without method. 150 pixels or more counts as seen;
3. applies the planned actions. The telling robot sends its message only if
   the picture really shows its object, and the script stops with an error
   if it does not. The other robot answers only when it really sees its
   object and has received the message.

It writes the pictures and `states.json` to `real/runs/<episode_id>/`, the
actions to `real/runs/<episode_id>_oracle.jsonl`, and the two `reference`
numbers into the episode line.

The drone's actions in the run file:

| Action | Format |
| --- | --- |
| Fly 1 or 2 cells | `{"type": "MOVE", "dir": "NW", "cells": 2}` (from the proposal) |
| Go up or down one level | `{"type": "HEIGHT", "levels": 1}` or `-1` |
| Turn 45° | `{"type": "LOOK", "yaw": 135}` |
| Tilt the camera | `{"type": "LOOK", "gimbal": "oblique"}` or `"nadir"` |

Look at the saved pictures afterwards. The shortest run can rest on a small,
distant view: here the drone sees the red car as 217 pixels from about 110 m.
If that is too little for your purpose, raise `SEEN_PIXELS` and run again.

## 18. Make the video and validate

```
python3 scripts/sim_video.py
python3 scripts/validate.py real/episodes/town03.jsonl
bash scripts/sim_setup.sh stop
```

The video shows the drone's picture, the ground robot's picture, the block
seen from above with both robots' paths, and the actions of the round. A
coloured frame and a label appear on a picture when the robot sees an
evidence object in it.

The validator applies the same ten rules as in part 1. Given a path, it
looks for the scene and the maps next to the episode file.

## 19. Checklist for a real data point

- [ ] The simulator was freshly started, or old vehicles were removed
- [ ] `sim_build.py` printed "is VALID"
- [ ] A second build gave the same counts
- [ ] `sim_run.py` ended with the correct answer
- [ ] You looked at the saved pictures: each evidence object is really there
- [ ] `validate.py real/episodes/town03.jsonl` prints `10 passed, 0 failed`
- [ ] The simulator is stopped when you are done

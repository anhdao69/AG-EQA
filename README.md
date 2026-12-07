# AG-EQA: one reference data point

AG-EQA is a benchmark where a drone (UAV) and a ground robot (UGV) explore a
city block, exchange short messages, and answer a question that neither can
answer alone. This repository holds one complete example so new team members
can see what a data point looks like, and a step-by-step
[tutorial](docs/TUTORIAL.md) on how to make one.

The project proposal, which defines the task, the navigation protocol and the
validity checks, is in [docs/PROPOSAL.md](docs/PROPOSAL.md).

![Replay of the example: the drone sees the red car in the yard and tells the ground robot, which drives to the bridge, sees the white car and answers No](media/example.gif)

The same replay as a video file: [media/example.mp4](media/example.mp4). It is
a diagram drawn from the data files, not simulator footage.

The repository now holds two data points:

| | Hand-made example | Real episode |
| --- | --- | --- |
| Where | `episodes/`, `scenes/`, `maps/`, `runs/`, `media/` | the same folders under `real/` |
| Episode | `town03_000142` | `town03_000001` |
| Scene | Drawn on paper, not the real Town03 | The real Town03 map in CARLA-Air |
| Certificate | Reasoned by hand | Measured by rendering in the simulator |
| Video | A diagram | The robots' real camera images |

The real episode is described in [its own section](#the-real-episode-recorded-in-carla-air)
below. Everything before that section is about the hand-made example.

> **Hand-made example.** Every position in this folder was chosen by hand, and
> the certificate was reasoned out on paper. Nothing here has been computed or
> checked in the simulator. The numbers are illustrative: they are consistent
> with each other, but they do not describe the real CARLA Town03.

## What a data point is

A data point (an "episode") is one question about one frozen city scene, with
four answer options and the index of the correct one. It also says where each
robot starts and what limits the team plays under. Finally it records which
objects hold the evidence, which robot can see each of them, and the result of
the checks showing that the question needs both robots.

## Files

| File | What it holds |
| --- | --- |
| `episodes/example.jsonl` | The episode: one JSON object on one line |
| `scenes/town03_s0142.json` | The objects in the scene: cars, building, yard walls, bridge |
| `maps/town03/uav_grid.json` | Where the drone may stand |
| `maps/town03/road_graph.json` | Where the ground robot may stand |
| `schema/episode.schema.json` | The formal definition of an episode line |
| `scripts/validate.py` | Checks that the example is well formed and consistent |
| `runs/town03_000142_oracle.jsonl` | The reference run of a scripted oracle, one round per line |
| `scripts/make_video.py` | Replays that run and draws the video |
| `media/example.mp4`, `media/example.gif` | The rendered video |
| `docs/TUTORIAL.md` | How to make a data point like this one, step by step |
| `docs/PROPOSAL.md` | The project proposal: the source of truth for the task and its rules |
| `scripts/sim_setup.sh`, `sim_build.py`, `sim_run.py`, `sim_video.py`, `sim_lib.py` | The CARLA-Air pipeline for the real episode |
| `real/` | The real episode and everything measured or recorded for it |

## The example in words

Question: *Is the car under the bridge the same colour as the car in the
walled yard?* The yard car is red and the bridge car is white, so the answer
is "No".

- The red car (`car_031`) sits in a yard closed in by 3 m walls. The ground
  robot cannot see over the walls. The drone sees it from above.
- The white car (`car_052`) sits under a wide, low road bridge. The drone
  cannot see under the deck. The ground robot sees it from the road.
- Three other vehicles stand in the open as distractors. One is a red car
  parked near the bridge, so a drone working alone is tempted to answer "Yes".

## Coordinates

All files use the same map coordinates, in metres. The block is 300 × 300 m.
The origin (0, 0) is its south-west corner, x grows to the east, y grows to
the north, and z is height above the ground. A yaw of 0 faces east (+x) and a
yaw of 90 faces north (+y).

- **Drone grid.** Cell `[i, j, k]` is the point x = 20·i, y = 20·j,
  z = 30 + 10·k. i and j run from 0 to 15, k from 0 to 5.
- **Road points.** Each has an integer id and an (x, y). Neighbours are 10 m
  apart.

## Top-down sketch

North is up. One text row is 10 m and two characters are 10 m, so shapes are
rounded to the nearest 10 m. The left column is y, the bottom row is x.

```
210                         ========: ========
200                         ========: ========
190                         ========: ========
180                         ========W ========
170                         ========: ========
160                         ========: ========
150                         ========o ========
140                             r   o
130                         o o o o 27
120           BBBBBBBBBBBBBBo
110           BBBBBBBBBBBBBBo
100           BBBBBBBBBBBBBBo
 90             ##      ##  o
 80             ##  UR  ##w o
 70             ##      ##  17
 60             ##########  o
 50         b               o
 40 o o o o o o o o o o o o o o o
y/x 60  80  100 120 140 160 180 200 220 240 260
```

| Mark | Meaning |
| --- | --- |
| `UR` | Drone start `U`, 50 m up, directly above the red car `R` (`car_031`) |
| `W` | White car under the bridge (`car_052`) |
| `17` | Ground robot start, road point 17 |
| `27` | Road point 27, the first point with a view under the bridge |
| `o` | Other road points |
| `BB` | Building, 45 m tall |
| `##` | Yard walls, 3 m tall (the north wall runs along the building, so the sketch hides it) |
| `==` | Bridge deck seen from above |
| `:` | The road passing under the deck |
| `r` `w` `b` | Distractors: red car, white van, blue car, all in the open |

## Structure sizes

The scene file gives one position per object (the centre of its base). The
sizes below complete the picture.

| Object | Footprint (m) | Height |
| --- | --- | --- |
| `building_01` | x 110–170, y 95–125 | 45 m |
| `wall_n`, `wall_s` | x 125–155 at y = 95 and y = 65 | 3 m |
| `wall_w`, `wall_e` | y 65–95 at x = 125 and x = 155 | 3 m |
| `bridge_01` (deck) | x 175–265, y 150–210 | underside 4 m above the road |
| `support_w` | x 175–215, y 150–210 | solid, ground to deck |
| `support_e` | x 225–265, y 150–210 | solid, ground to deck |
| Cars | 4.5 m long, 1.8 m wide | 1.5 m |

The road under the bridge is the 10 m gap between the two supports (x 215–225).
It is a 60 m long, 4 m high passage open only at its south end (y = 150) and
north end (y = 210).

## Every field of the episode

| Field | Plain meaning | Value here |
| --- | --- | --- |
| `episode_id` | Name of this question: town, then a 6-digit number | `town03_000142` |
| `scene_id` | Which scene file to load from `scenes/` | `town03_s0142` |
| `question_type` | Kind of question. One of `find_inspect`, `count`, `compare`, `spatial`, `route`, `verify` | `compare` |
| `question` | The text both robots receive | "Is the car under the bridge the same colour as the car in the walled yard?" |
| `options` | The four possible answers, in order | Yes / No / There is no car under the bridge / There is no car in the yard |
| `answer` | Position of the correct option, counting from 0 | `1`, which is "No" |
| `start.uav.cell` | Drone start as grid cell `[i, j, k]` | `[7, 4, 2]` = (140, 80), 50 m high |
| `start.uav.yaw` | Direction the drone faces, a multiple of 45 | `90` (north) |
| `start.uav.gimbal` | Camera tilt: `nadir` is straight down, `oblique` is forward | `nadir` |
| `start.ugv.node` | Ground robot start as a road point id | `17` = (180, 70) |
| `start.ugv.yaw` | Direction the ground robot's camera faces | `0` (east) |
| `limits.rounds` | Most rounds the team may play | `60` |
| `limits.message_bytes` | Most bytes the robots may send each other in total | `16000` |
| `limits.uav_floor_m` | Lowest height the drone may fly, in metres | `30` |
| `evidence` | The objects the answer depends on, one entry each | 2 entries |
| `evidence[].object_id` | Id of the object in the scene file | `car_031`, `car_052` |
| `evidence[].zone` | Kind of place: `open`, `covered` (hidden from above), `hidden_from_street` | `hidden_from_street`, `covered` |
| `evidence[].visible_to` | Which robots can see it from somewhere they are allowed to stand | `["uav"]`, `["ugv"]` |
| `certificate.uav_alone` | Can the drone answer by itself? Must be false | `false` |
| `certificate.ugv_alone` | Can the ground robot answer by itself? Must be false | `false` |
| `certificate.blind_guess` | Can a model guess the answer from the text alone, with no images? Must be false | `false` |
| `certificate.team_oracle` | Can a team that is told where everything is answer it? Must be true | `true` |
| `reference.oracle_rounds` | Rounds the reference run takes (a scripted team that knows where the evidence is) | `7` |
| `reference.oracle_path_m` | Metres both robots travel in the reference run, added together | `100` |

## Why each robot sees only half (worked by hand)

**Drone and the yard car.** The drone starts at (140, 80, 50), directly above
`car_031` at (140, 80, 0) with its camera pointing straight down. Nothing is
between them, so it sees the red car.

**Ground robot and the yard car.** The walls are 3 m tall and a ground camera
sits about 1.5 m up on flat ground, so no road point sees over them. The
nearest road points are 25 m from the walls and there is no gate.

**Ground robot and the bridge car.** Road point 27 is at (220, 130), on the
centre line of the passage. The car is 50 m straight ahead to the north with
nothing in between. Road point 26 at (210, 130) does not see it: the line from
there to the car crosses y = 150 at x = 214, inside the west support.

**Drone and the bridge car.** A sightline from the car must leave through the
south or north opening without rising above the 4 m deck.

- South: the nearest part of the car is at y = 177.75, which is 27.75 m from
  the opening at y = 150. The steepest sightline rises 4 m over that distance.
  At the block edge (y = 0, 177.75 m from the car) it has reached
  4 × 177.75 / 27.75 = 25.6 m.
- North: the car ends at y = 182.25, also 27.75 m from the opening at y = 210.
  At the block edge (y = 300, 117.75 m away) the sightline has reached
  4 × 117.75 / 27.75 = 17.0 m.

Both are below the 30 m floor, so no drone cell sees the car. The margin is
small: a deck 40 m wide instead of 60 m would give 4 × 177.75 / 17.75 = 40 m
to the south, and the drone could see the car from far down the road. With a
floor of 15 m this bridge no longer hides the car.

**Blocked drone cells.** The building covers grid points x = 120, 140, 160
(i = 6, 7, 8) and y = 100, 120 (j = 5, 6). It is 45 m tall, so the levels at
30 m and 40 m (k = 0, 1) are blocked: 12 cells. The start cell `[7, 4, 2]` is
not one of them.

## How `reference` was worked out

The oracle is a scripted team that already knows where the evidence is. It
follows the rules in the proposal plus the assumptions listed below. Its run
is the shortest possible here: the ground robot must face north from a road
point on x = 220, the nearest of those is 100 m away (4 moves), and its camera
needs 2 turns. The real episode's run is found by an exhaustive search instead.

Ground robot route: 17 → 18 → … → 23 along x = 180 (6 steps), then
23 → 24 → 25 → 26 → 27 along y = 130 (4 steps). That is 10 steps of 10 m.

| Round | Drone | Ground robot |
| --- | --- | --- |
| 1 | Sees the red car in its first image. Sends its colour and where the bridge is. | Moves 17 → 20 (30 m) |
| 2 | Waits | Receives the message. Moves 20 → 23 (30 m) |
| 3 | Waits | Moves 23 → 26 (30 m) |
| 4 | Waits | Moves 26 → 27 (10 m) |
| 5 | Waits | Turns camera 0 → 45 |
| 6 | Waits | Turns camera 45 → 90 (north) |
| 7 | Waits | Sees the white car. Answers "No". |

- `oracle_rounds` = 4 moves + 2 turns + 1 answer = **7**
- `oracle_path_m` = 0 m (drone) + 100 m (ground robot) = **100**

## Run the validator

From this folder:

```
python3 scripts/validate.py
```

It needs Python 3 only. If the `jsonschema` package is installed it is used
for rule 1; otherwise a small built-in checker does the same job. Each of the
10 rules prints `PASS`, `FAIL` or `SKIP`, and the exit code is 0 only if none
fails. `SKIP` means a file the rule needs does not exist: the hand-made
example has no measured certificate, so rule 10 is skipped. The file may hold
any number of episodes, one per line.
Expected output:

```
PASS  1. line parses and matches the schema valid JSON, matches the schema (jsonschema)
PASS  2. answer is a valid index            answer 1 -> 'No'
PASS  3. drone start cell is legal          cell [7, 4, 2] = (140, 80) m at 50 m high, free, floor 30 m
PASS  4. ground robot start node exists     node 17 = (180, 70) m
PASS  5. evidence objects match the scene   2 evidence objects found with matching zones
PASS  6. evidence is split between robots   1 drone-only, 1 ground-only
PASS  7. certificate agrees with evidence   uav_alone, ugv_alone, team_oracle follow from visible_to; blind_guess is false
PASS  8. episode line is under 2 KB         708 bytes (limit 2048)
PASS  9. reference matches the run file     run file gives 7 rounds and 100.0 m, as in reference
SKIP 10. visible_to matches measurements    no measured certificate town03_000142.json

1 episode: 9 passed, 0 failed, 1 skipped
```

The validator checks that the files agree with each other. Rule 9 replays the
run file and compares its rounds and metres with `reference`. Rule 10
compares `visible_to` with the measured counts when they exist. It does not
check the hand-made geometry: whether a wall really hides a car is argued by
hand above.

## Make the video

```
python3 scripts/make_video.py
```

This needs Pillow and ffmpeg. The script first replays
`runs/town03_000142_oracle.jsonl` and checks every action against the rules
and against `reference`. It then draws each frame and writes
`media/example.mp4` and `media/example.gif`. The format of the run file is
described in the [tutorial](docs/TUTORIAL.md).

## The real episode, recorded in CARLA-Air

![Recorded episode: the drone's camera, the ground robot's camera, a map of the block and what each robot did](real/media/episode.gif)

The same recording as a video file: [real/media/episode.mp4](real/media/episode.mp4).

Question: *Is the car in the tunnel the same colour as the car in the
courtyard?* The answer is "No".

- A red car (`car_001`) stands in the courtyard of a building in the
  north-west of the block. The building closes it in, apart from one narrow
  passage that no road point can see the car through.
- A white car (`car_002`) stands about 60 m inside the road tunnel in the
  north-east of the block, round a bend.
- A red car, a white van and a blue car are parked in the open as distractors.

### What was measured in the simulator

| What | Result |
| --- | --- |
| Drone grid | 1,529 free cells, 7 blocked (roofs up to 45 m) |
| Road graph | 245 road points, 261 edges |
| `car_001` (courtyard) | Seen from 591 drone cells and from 0 road points |
| `car_002` (tunnel) | Seen from 0 drone cells and from 32 road points |
| Certificate | `uav_alone` false, `ugv_alone` false, `team_oracle` true |
| Outside the block | In a 60 m band around it, 0 of 865 road points see `car_001` and 0 of 1,368 drone cells see `car_002` |
| States that see their object | 761 drone states (cell, direction, tilt) see `car_001`; 41 ground states (road point, direction) see `car_002` |
| Shortest run | Correct answer in round 10; drone travelled 20 m, ground robot drove 196 m, 86 message bytes |

"Seen" is tested like this: a camera is put at the drone cell or road point
and aimed straight at the object through a narrow 20° lens. The picture is
rendered twice, with the object and without it, and the object counts as seen
if at least 5 pixels belong to it. The numbers are in
`real/certificates/town03_000001.json`.

In the recorded run an object counts as seen when it covers at least 150
pixels of the robot's normal 1280 × 720, 90° image. The red car covered 217
pixels of the drone's image in round 4; the white car covered 2,016 pixels of
the ground robot's image in round 10.

The recorded run is the shortest possible one under the rules in
`scripts/sim_run.py`. Every state from which a robot might see its object was
rendered, and a search over all legal actions then found the fewest rounds
and, among those, the least distance. It surprised me: the drone does not fly
to the courtyard. It moves one cell, turns, tilts its camera forward and
spots the red car from about 100 m away.

### Known limits of this episode

- **It is probably guessable.** Two cars usually differ in colour, and "No"
  is the correct answer, so a model that sees nothing may still get it right.
  The proposal's guessing check was not run.
- **A real model has not solved it.** The white car covers about 2,000 of
  921,600 pixels in the ground robot's image, under yellowish tunnel light.
- **Only the 30 m floor was tested.** The proposal also asks for 15 m and 5 m.
- **The evidence is close to the block edge.** The courtyard car is 12.5 m
  from the west edge and the tunnel car 12 m from the east edge; the two
  places are 275 m apart, so a 300 m block cannot give more room. To show the
  result does not depend on where the edge was drawn, the test was repeated
  in a 60 m band outside the block, with the result in the table above.
- **"Seen" is generous at 150 pixels.** In the shortest run the drone sees
  the red car as a 217-pixel patch, partly behind a roof edge. The colour is
  readable at full resolution, but a model may miss it. A higher threshold
  would make the drone fly closer and the run longer. The threshold is a
  benchmark decision that the proposal has not made.
- **The shortest run depends on rules the proposal leaves open:** 45° camera
  turns, "oblique" meaning level with the horizon, and height changes
  counting as distance.
- **Road points are not exactly 10 m apart.** Edges are 9.5 to 21.3 m long
  (11.3 m on average), so a 30 m move is usually two road points.

### What is and is not real

- **Real:** the map, the camera images, the blocked cells, the road points,
  and the three geometric parts of the certificate.
- **Not tested:** `blind_guess` is written as `false` but no AI model was
  asked to guess. That check needs a model.
- **Scripted:** the two robots are driven by a script that knows where the
  cars are (the oracle). No AI model plays in this recording.
- **Robots are cameras.** Each robot is a camera placed on its grid cell or
  road point, as the proposal describes. CARLA-Air's flying drone model is
  present in the world but is not used.

### Run it yourself

You need an NVIDIA GPU, about 25 GB of disk, `curl`, `unzip` and
[uv](https://docs.astral.sh/uv/). No screen is needed.

```
bash scripts/sim_setup.sh install      # once: download CARLA-Air and make the Python environment
bash scripts/sim_setup.sh start        # start the simulator and load Town03
~/ag-eqa-sim/venv/bin/python scripts/sim_build.py    # maps, scene and certificate (about 2 minutes)
~/ag-eqa-sim/venv/bin/python scripts/sim_run.py      # find, play and record the shortest run (about 2 minutes)
python3 scripts/sim_video.py                         # make the video
python3 scripts/validate.py real/episodes/town03.jsonl
bash scripts/sim_setup.sh stop
```

The step-by-step explanation is in [part 2 of the tutorial](docs/TUTORIAL.md#part-2-a-real-data-point-in-carla-air).

### Files under `real/`

| File | What it holds |
| --- | --- |
| `real/episodes/town03.jsonl` | The episode, same format as the hand-made one |
| `real/scenes/town03_s0001.json` | The spawned vehicles and the two structures |
| `real/maps/town03/frame.json` | Where the block sits in CARLA's Town03 |
| `real/maps/town03/uav_grid.json` | The drone grid with blocked cells measured by ray casts |
| `real/maps/town03/road_graph.json` | Road points taken from CARLA's lane centre lines |
| `real/certificates/town03_000001.json` | How many cells and road points see each object |
| `real/runs/town03_000001_oracle.jsonl` | The actions of the recorded run |
| `real/runs/town03_000001/` | Both camera images for every round, the block seen from above, and `states.json` |
| `real/media/episode.mp4`, `episode.gif` | The video |

The real data needed four things the hand-made format did not have. They are
additions, not changes: scene objects carry a `yaw`, road points carry a `z`,
`frame.json` ties block coordinates to the simulator, and the certificate
file records the measurements.

## Assumptions

The proposal leaves these open. The example assumes:

1. A ground robot move covers up to 30 m measured along the road, and may go
   round a bend.
2. Moving does not change where a robot's camera points. The ground robot
   turns its camera 45° per round, like the drone.
3. A camera must face an object to see it (90° field of view), and an object
   exactly on the edge of the image does not count. With the camera at yaw 45
   at road point 27, the bridge car is on the image edge, so a second turn is
   needed. There is no maximum viewing distance: a clear line of sight counts
   as visible.
4. The ground robot's camera is 1.5 m above the ground.
5. A message sent in one round arrives at the start of the next.
6. `oracle_path_m` is the sum of both robots' travel. Turning adds nothing.
   A drone height change adds 10 m. The drone's "oblique" camera is level
   with the horizon.
7. `message_bytes` is 16000, reading "16 KB" as 16,000 bytes rather than
   16,384.
8. The six `question_type` names in the schema are short forms of the six
   types listed in the proposal. Only `compare` is used here.
9. Every question has exactly four options.
10. The proposal names three validity checks, but the certificate has four
    results. Here `uav_alone` is check 1, and `ugv_alone` is treated as its
    mirror image for the ground robot.
11. The zone the proposal calls "hidden from above" is written `covered`.

12. The run file in `runs/` uses a format made up for this example. The
    proposal defines only the drone's move action.

## Suggested changes

Fields that seem to be missing. None of them is used in this example.

1. **Size of scene objects** (for example `size: [length, width, height]`).
   Without it the scene file cannot say how big the building, walls or bridge
   are, so visibility cannot be computed from the file. Here the sizes live
   only in this README.
2. **The property that matters for each evidence item** (for example
   `attribute: "colour"`). The evidence list says which objects matter but
   not what about them.
3. **Camera settings** (field of view, ground camera height, maximum viewing
   distance), stored once per benchmark. The certificate depends on them.
4. **Which road points belong to which road**, in the road graph. The move
   rule "up to 30 m ahead, or onto another road at a junction" needs it.

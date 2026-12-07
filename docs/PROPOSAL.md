# AG-EQA project proposal

Dec 7, 2026 · @Anh Dao

## The idea in one minute

AG-EQA is a test for a team of two robots, a drone and a ground robot, that must answer a question about a city block together. Neither robot can answer alone, because each one sees only part of the scene.

The team has to do three things: explore, send each other short messages, and agree on one answer. We score how well today's AI models do this and where they fail.

The name stands for Air–Ground Embodied Question Answering.

## Five terms you need

| Term | Plain meaning |
| --- | --- |
| UAV | A drone. It flies and sees the city from above. |
| UGV | A ground robot, like a small self-driving car. It sees the city at street level. |
| Embodied question answering (EQA) | The AI is not handed a photo. It must move around to find what it needs before it answers. |
| VLM (vision-language model) | An AI model that reads both images and text. It is the "brain" we put inside each robot. |
| Benchmark | A fixed set of tasks with fixed scoring rules, so different AI systems can be compared fairly. |

## The problem: each robot sees half the city

A drone and a ground robot look at the same street and see different things.

&#91;embedded content: side view of a street · what each robot can see\]

The drone must stay above the dashed line, so it cannot look under the bridge or read small details. The ground robot cannot see over walls or onto roofs. A question that needs one thing from each side cannot be answered by either robot alone.

## A worked example

One question shows the whole game: the drone finds half of the evidence, tells the ground robot where to go, and the ground robot finds the other half.

&#91;embedded content: worked example · 4 steps, 1 message\]

A good team sends a short, useful message like the one above. A weak team wanders, sends nothing useful, or guesses from half the evidence. The wrong answer options are written to catch a team that has only one half.

## How the robots move: the navigation protocol

Both robots move in turns on a fixed set of points, like pieces on a board. The simulator places each robot directly on the point it chooses, so nobody has to steer or fly.

&#91;embedded content: where the robots can stand · drone grid and road points\]

The drone has about 1,500 standing points: 16 × 16 points on each of 6 levels, minus the ones inside tall buildings. The ground robot has a road point every 10 m. Both robots use the same map coordinates, so a message like "bridge at (220, 180)" means the same place to both.

**One round**

1. Each robot receives one camera image, its position, and any messages sent to it in the previous round.
2. Each robot picks exactly one action.
3. The simulator applies both actions at the same time.
4. This repeats for at most 60 rounds. The game ends when one robot gives the answer.

**The actions**

| Action | Drone | Ground robot |
| --- | --- | --- |
| Move | 1 or 2 grid cells in one of 8 directions (20 or 40 m) | To a road point up to 30 m ahead, or onto another road at a junction |
| Change height | Up or down one level (10 m), never below 30 m | Not available |
| Look | Turn 45°, or tilt the camera straight down or forward | Turn the camera |
| Send | A message to the other robot; it counts against the 16 KB limit | Same |
| Answer | Pick one option; this ends the game | Same |
| Wait | Do nothing this round | Same |

If a robot picks a move that is not allowed, such as flying into a building, it stays where it is and loses the round.

**Fixed conditions.** The city block is 300 × 300 m. Both robots start at known positions and receive the question as text. Nothing in the scene moves or changes. The team may exchange at most 16 KB per question, which is roughly 16,000 characters of text or one small thumbnail image.

**Why the drone has a minimum height.** Flying low over a street is unsafe and unreliable: there are people and traffic below, wires, trees and lamp posts in the way, and weak GPS between tall buildings. Real operators keep drones well above street level for these reasons.

This rule is what makes the ground robot necessary. From 30 m the drone cannot read small details or look under cover. We will also repeat the experiments with floors of 15 m and 5 m to show how the results change.

**Why a grid.** A fixed set of points lets a computer test every place the drone could stand. That is how we prove, for each question, that the drone cannot see all the evidence alone.

**Why messages are limited.** Real radio links are limited, and a limit forces the robots to choose what is worth saying instead of sending every image.

## How we know a question needs both robots

Every question must pass three checks before it enters the test. This is the main thing that sets AG-EQA apart: the need for teamwork is checked per question, not assumed.

&#91;embedded content: validity check · 3 checks per question\]

Check 1 is pure geometry and uses the flight rule above: if the drone could see everything from any allowed position, the question is thrown out. Checks 2 and 3 use AI models to catch questions that are guessable or unsolvable.

## How we score

We report five numbers. The second one is the most important.

| Number | What it tells us |
| --- | --- |
| Team accuracy | Share of questions the team answers correctly with the 16 KB message limit. |
| Collaboration gain | Team accuracy minus the accuracy of the best single robot. Near zero means the robots are not really cooperating. |
| Accuracy at each message limit | Accuracy at 0, 1 KB, 16 KB, 256 KB and unlimited. It shows how much talking helps. |
| Efficiency | How far the robots travel to reach a correct answer. |
| Cause of failure | For each wrong answer: the evidence was never found (exploration), it was found but not shared (communication), or the team had everything and still answered wrong (reasoning). |

## The simulator

We use CARLA-Air, an open-source simulator that puts a drone and ground vehicles in the same city. It is built on CARLA, a widely used driving simulator.

- Code: [CARLA-Air on GitHub](https://github.com/louiszengCN/CarlaAir)
- Paper: [arXiv 2603.28032](https://arxiv.org/abs/2603.28032)
- Base simulator: [CARLA](https://carla.org)

| What | Our choice | Why |
| --- | --- | --- |
| City scenes | About 6 ready-made CARLA towns | No 3D modelling needed |
| Robots | Each robot is a camera placed at a position | No flight or driving physics to tune, and results repeat exactly |
| World | Static: nothing moves | The same question always shows the same scene |
| Images | One colour image per robot per round | It is what an AI model can read |
| Speed | Under about one second per round | The AI model is the slow part, not the simulator |

**One caution.** CARLA-Air's code was last updated in August 2026 and its license is non-commercial. Our code uses only the standard CARLA interface, so it also runs on plain CARLA if CARLA-Air becomes a problem.

## The benchmark

The benchmark is a fixed set of about 1,300 questions with scoring code. It only tests AI models; it does not train them.

**Target size**

| Item | Target |
| --- | --- |
| Towns | 6 |
| Development questions (for tuning a method) | 300 |
| Test questions (for the final score) | 1,000 |
| Mini-test: a fixed part of the test set, for expensive AI models | 300 |
| Question types | 6, about 165 test questions each |
| Real-image questions | 150–300 |
| Questions also played by human pairs | 150–300 |

With 1,000 test questions, a measured accuracy is precise to about ±3 points at 95% confidence. On the 300-question mini-test it is about ±6 points.

**Sizes of similar benchmarks**

| Benchmark | Task | Total size | Used for testing |
| --- | --- | --- | --- |
| [HM-EQA](https://github.com/Stanford-ILIAD/explore-eqa) | One indoor robot answers a question | 500 | 500 |
| [OpenEQA](https://github.com/facebookresearch/open-eqa), active part | One indoor robot answers a question | 557 | 557, often a 184-question subset |
| [CommCP](https://arxiv.org/abs/2602.06038) | 2–3 indoor robots answer a question | 420 | 420 |
| [CityEQA](https://arxiv.org/abs/2502.12532) | One drone answers a question | 1,412 | 200 |
| [AGOS](https://github.com/Yomier/AGOS-Bench) | Drone + ground robot find a vehicle | 2,125 | 300 |
| [AirGroundVLN](https://arxiv.org/abs/2610.10421) | Drone + ground robot follow an instruction | 10,281 | 1,810 |

A 1,000-question test set is larger than every question-answering test set in this list, and about half the size of the largest air–ground test set. The two biggest totals include training data, which AG-EQA does not provide. Sizes were checked between November 5 and December 7, 2026.

**What one question contains**

| Part | Example |
| --- | --- |
| Town | Town03 |
| Start positions | Drone at (140, 80), 50 m high; ground robot at road point 17 |
| Question | Is the car under the bridge the same colour as the car in the walled yard? |
| Options | A: Yes. B: No. C: There is no car under the bridge. D: There is no car in the yard. |
| Correct answer | B |
| Evidence record | Which objects matter, which robot can see each one, and the results of the three checks |
| Limits | 60 rounds, 16 KB of messages |

**How the questions are made**

1. Place objects in each town in three kinds of places: open, hidden from above, and hidden from the street.
2. Write questions automatically from templates. The six types are: find then inspect, count, compare two places, spatial relation, route or blockage, and verify among look-alikes.
3. Run the three checks on every question.
4. Keep only the questions that pass. The pass rate is unknown until the pilot, so we generate several times more candidates than we need.

**What else is included**

- **Baselines.** Existing AI models with no extra training, from a blind guess, to one robot alone, to a full team that chats.
- **Human reference.** Pairs of people play the same game through the same message limit.
- **Real-image check.** The 150–300 real-image questions use real aerial and street photos, to show the results are not an artefact of simulation.
- **Release.** Questions, scoring code and the question generator, all public.

**How it differs from the closest existing work**

| Work | Robots | Task |
| --- | --- | --- |
| [AGOS](https://arxiv.org/abs/2609.08402) | Drone + ground robot | Find a target object |
| [AirGroundVLN](https://arxiv.org/abs/2610.10421) | Drone + ground robot | Follow a navigation instruction |
| CityEQA | One drone | Answer a question about a city |
| AG-EQA (this proposal) | Drone + ground robot | Answer a question about a city |

As of December 7, 2026, we found no benchmark that combines the three things AG-EQA has together: question answering by an air–ground team, a per-question check that both robots are needed, and a message limit.

## A simple method: one LLM per robot

The simplest team gives each robot its own AI model (an LLM that can read images). The two models never share memory. They can only talk through messages.

&#91;embedded content: simple method · one LLM per robot, 4-step loop\]

Both robots run the same four steps every round. The simulator sits between them: it moves the robots and carries their messages.

**What the LLM reads each round**

- The question and its role ("you are the drone")
- The current camera image
- Its own position
- A short list of allowed moves, about 20 for the drone
- Its own notes from earlier rounds
- Messages from the other robot

The LLM never sees the full list of 1,500 points. It only sees the moves next to it.

**What the LLM writes.** One action in a fixed format, for example:

```json
{"type": "MOVE", "dir": "NE", "cells": 2}
```

**Two tricks that keep it cheap**

1. **Notes instead of old images.** After each round the LLM adds one line to its notes, such as "red car in yard at (140, 80)". Old images are thrown away.
2. **Far goals.** The LLM can name a far place, such as "go to (220, 180)". A simple path planner then walks there step by step. The LLM is asked again only on arrival or when a message comes in.

**A simple teamwork rule**

1. The drone scouts first, because it is fast and sees wide.
2. The drone sends what it found and where the ground robot should go.
3. The ground robot drives there and inspects.
4. Whichever robot holds both halves of the evidence gives the answer.

**Why one LLM per robot.** If a single LLM saw both cameras, information would flow between the robots for free and the message limit would mean nothing. We still run that single-LLM version once, only as an upper bound to compare against.

**No training is needed.** The benchmark targets agentic solutions: existing AI models used as they are, guided by prompts, notes and tools. Every baseline in this proposal works that way. The question generator is public, so anyone who wants to train a model can create practice questions in the development towns, but the test towns stay unseen.

## Plan and risks

The work takes about 16 weeks, with a stop-or-go checkpoint after week 2. The target venue is NeurIPS 2027 Evaluations & Datasets; its deadline is not announced yet.

1. **Weeks 1–2: feasibility checkpoint.** Run the simulator with both cameras, compute what each robot can see, and count the usable hiding places in each town at drone floors of 30 m, 15 m and 5 m.
2. **Weeks 3–6: scenes and questions.** Build the question generator and 200 pilot questions, then run the three validity checks on them.
3. **Weeks 7–10: full test set and baselines.** Generate the full set, run the AI baselines, and collect the human-pair reference.
4. **Weeks 11–12: experiments.** Vary the message limit and the drone floor, and run the real-image set.
5. **Weeks 13–16: paper and release.**

**The checkpoint passes if** six towns load, the aerial images look acceptable, visibility can be measured, and each town has enough places hidden from the drone and enough hidden from the street. If not, the project stops there.

| Risk | What we do about it |
| --- | --- |
| Too few places are truly hidden from a drone | Measured at the week-2 checkpoint, before any large effort |
| Seen as a small step beyond AGOS | Lead with the three-part difference, and run our baselines on AGOS as well |
| Simulation only | The real-image set of 150–300 questions |

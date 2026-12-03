---
name: z-awesome-gamedev
description: >
  Use for any game-development request, even if the user never says skill or
  router: make or debug a game, a player, a level, an enemy, a shader, UI, a
  camera, game feel, physics, input, audio, a save, multiplayer, AI, dialogue,
  procedural content, or performance, in Godot, Unity, Unreal, Bevy, Phaser,
  PixiJS, three.js, LOVE, pygame, or Roblox, and for a platformer, roguelike,
  RPG, FPS, tower defense, card game, visual novel, survival, puzzle, game jam,
  Steam, or itch page. Also when they say FAST or SLOW. The default is FAST.
when_to_use: >
  Use when building or fixing game code, picking an engine skill, or shipping a
  game. FAST is the default. SLOW only when the user asks for it.
metadata:
  models: glm-5.3-flash | deepseek-flash | glm-5.3 | glm-5.4 | deepseek-v4-pro | claude-sonnet-5.5
  harness: zcode | dsh
license: Apache-2.0
---

# Game-dev router (ZCode)

This folder is one ZCode skill. The 66 catalog files under `skills/` are not
separate skills. Read `z-awesome-gamedev-router/SKILL.md` and follow its routing table. A rule
in the Mode section below wins when the two disagree.

A catalog file is `skills/<category>/<name>/SKILL.md`. Categories are
`godot`, `unity`, `unreal`, `web-engines`, `other-engines`, `disciplines`,
`genres`, and `workflows`. The bare name in the router (`z-awesome-gamedev-godot-2d-movement`,
`z-awesome-gamedev-platformer`) is the `<name>` folder.

## Mode

The default is FAST. SLOW starts only on a directive: SLOW, slow mode,
che do slow, che do chat luong, quality mode, or uu tien chat luong at the
head of its sentence or after an imperative (dung, chay, chuyen sang). A
question or complaint that merely mentions SLOW keeps FAST. A later
FAST, or a refusal of SLOW, returns to FAST. Do not ask which mode.

### FAST

Correct and fast. One fingerprint of the project, then read at most 3 catalog
`SKILL.md` files, on the main thread, in one message. Do not launch an agent
to read the catalog, and do not open a whole category.

Make the change. Run the check that chosen skill already names, or the
project's existing test command when it has one.

Agents are only for three disjoint areas of the user's project, at most 3.
In that same message run `sleep 1200 && echo LANE-WATCH` in the background.
On LANE-WATCH, TaskStop a silent agent, retry it once, then finish that area
on the main thread. Do not wait on a notification that never comes.

### SLOW

Quality first. Speed is not the goal. Use the same route and the same 3
catalog skills, and also read every `references/` file those bodies tell you
to open before you write.

After the edit, check the diff against those rules and fix every miss before
you stop. Do not open a second copy of the same task.

At most 4 agents, and `sleep 2700 && echo LANE-WATCH`, with the same stop
rule. If the engine is unknown and the task needs one, use Godot and say so
in one line. Do not ask.

## ZCode

- No `model` argument on an Agent call. The lane uses the session model.
- Do not read the `skills/` tree to discover it. The router table is the index.
- A lane that only reads one file is a Read, not an agent.

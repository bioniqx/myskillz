---
name: z-awesome-gamedev-router
description: >
  Routes any game-development request to the right specialized skill(s): it detects the engine
  (Godot, Unity, Unreal, Bevy, Phaser, PixiJS, three.js, LÖVE, pygame, Roblox) and the task, then
  reads the chosen skill before acting. Use to make a game or to decide which skill applies — for
  players, levels, enemies, shaders, UI/UX, cameras, game feel, physics, input, audio, saving,
  multiplayer, AI, dialogue, procedural generation, or performance, for genres (platformer,
  roguelike, RPG, FPS, tower-defense, card game, visual novel, survival-crafting, puzzle), and for
  shipping (game jam, Steam, itch). Start here
  when unsure which gamedev skill to use.
license: Apache-2.0
compatibility: Engine-agnostic dispatcher over the skill collection (66 skills, 8 categories)
metadata:
  engine: none
  category: router
  difficulty: beginner
---

# Master Router — Game-Development Skill Dispatcher

ZCode loads the parent `SKILL.md` (`z-awesome-gamedev`). That file's Mode
section wins when it conflicts with a step here. This file stays the
dispatcher: its tables are the index.

The entry point for game-development work. It fingerprints the project to pick **one** engine,
classifies the task from the request, names the **minimal** set of specialized skills, and tells
you to read them before acting. It **dispatches and composes** — it does not re-teach engine APIs.

## When to use

- Use at the **start of any game-development request** — building or debugging a game, level,
  player, enemy, shader, UI, save system, multiplayer, input, audio, AI, dialogue, or procedural
  content — to decide which skill(s) to load.
- Use when the user names an engine or genre, says "make a game", or asks "which skill should I
  use?".

**When *not* to use:** once the right skill is loaded and the task is squarely inside it, work
from that skill — don't re-run the router every turn. Re-route only when the task **pivots** to a
new engine or concern (router step 6).

## Routing algorithm

1. **Detect engine** — project fingerprint → at most one engine skill set (or "unknown"). §1.
2. **Classify task** — phrasing → discipline(s) + at most one genre + workflow(s). §2.
3. **Resolve** — the minimal set: engine skill(s) + discipline(s) + genre + workflow(s). §3.
4. **Read (disclosure)** — open only the chosen `SKILL.md` bodies; `references/` only on demand. §4.
5. **Compose** — order: engine fundamentals → discipline concept → genre glue → workflow. §5.
6. **Fallback** — engine unknown or no skill fits → ask or default to Godot; state any gap. §6.

---

## 1. Engine detection (project fingerprint)

Scan for the highest-confidence signal; **choose exactly one** engine. Stop at the first match.

| # | Engine | Primary signal | Skill set (bare names) |
|:-:|--------|----------------|------------------------|
| 1 | Godot | `project.godot` | `z-awesome-gamedev-godot-*` |
| 2 | Unreal | `*.uproject` | `z-awesome-gamedev-unreal-*` |
| 3 | Unity | `Assets/` **and** `ProjectSettings/ProjectVersion.txt` | `z-awesome-gamedev-unity-*` |
| 4 | Bevy | `Cargo.toml` with a `bevy` dependency | `z-awesome-gamedev-bevy-ecs` |
| 5 | Phaser | `package.json` dep `phaser` | `z-awesome-gamedev-phaser-core`, `z-awesome-gamedev-phaser-arcade-physics` |
| 6 | PixiJS | `package.json` dep `pixi.js` | `z-awesome-gamedev-pixijs-rendering` |
| 7 | three.js | `package.json` dep `three` | `z-awesome-gamedev-threejs-scene-setup`, `z-awesome-gamedev-threejs-gltf-loading`, `z-awesome-gamedev-threejs-materials-lighting` |
| 8 | LÖVE | `conf.lua` / `main.lua` calling `love.*` | `z-awesome-gamedev-love2d-core` |
| 9 | pygame | `*.py` with `import pygame` | `z-awesome-gamedev-pygame-core` |
| 10 | Roblox | `*.rbxl(x)` / `*.project.json` (Rojo) | `z-awesome-gamedev-roblox-luau`, `z-awesome-gamedev-roblox-datastores` |

Skill sets are named by **bare skill names**, unique repo-wide (no folder paths); `*` expands to
every skill whose name has that prefix (§3a lists them all).

For secondary signals, the Godot-C#/Unity/Bevy and multi-web disambiguation rules, monorepos,
and plain-text engine mentions, read `references/engine-detection.md`.

## 2. Task classification (phrasing → category)

After the engine, read the request for task signals (three **additive** categories):

- **disciplines** (cross-engine concepts): `z-awesome-gamedev-game-ai`, `z-awesome-gamedev-procedural-gen`, `z-awesome-gamedev-dialogue-systems`,
  `z-awesome-gamedev-save-systems`, `z-awesome-gamedev-audio-design`, `z-awesome-gamedev-shader-programming`, `z-awesome-gamedev-physics-tuning`, `z-awesome-gamedev-level-design`,
  `z-awesome-gamedev-input-systems`, `z-awesome-gamedev-game-feel`, `z-awesome-gamedev-camera-systems`, `z-awesome-gamedev-game-ui-ux`, `z-awesome-gamedev-performance-optimization`.
  Triggered by concept words ("pathfinding", "save slots", "fragment shader", "screen shake",
  "camera follow", "HUD/menu", "optimize/low FPS").
- **genres** (whole-game templates): `z-awesome-gamedev-platformer`, `z-awesome-gamedev-roguelike`, `z-awesome-gamedev-rpg`, `z-awesome-gamedev-fps-shooter`,
  `z-awesome-gamedev-tower-defense`, `z-awesome-gamedev-card-game`, `z-awesome-gamedev-visual-novel`, `z-awesome-gamedev-survival-crafting`, `z-awesome-gamedev-puzzle`. Triggered by genre
  words ("make a roguelike", "deckbuilder").
- **workflows** (process/shipping): `z-awesome-gamedev-game-jam`, `z-awesome-gamedev-prototype-fast`, `z-awesome-gamedev-steam-publish`,
  `z-awesome-gamedev-itch-publish`. Triggered by process words ("publish on Steam", "vertical slice").

File signals sharpen this: `*.yarn`/`*.ink` → `z-awesome-gamedev-dialogue-systems`/`z-awesome-gamedev-visual-novel`; `steam_appid.txt`
→ `z-awesome-gamedev-steam-publish`; `*.inputactions` → `z-awesome-gamedev-unity-input-system`.

## 3. Routing table (task → category → skill)

### 3a. Engine skills — read the one matching the detected engine + sub-task

- **Godot**: language `z-awesome-gamedev-godot-gdscript` / `z-awesome-gamedev-godot-csharp`; structure
  `z-awesome-gamedev-godot-nodes-scenes`, `z-awesome-gamedev-godot-signals-groups`; 2D `z-awesome-gamedev-godot-2d-movement`, `z-awesome-gamedev-godot-tilemap`; 3D
  `z-awesome-gamedev-godot-3d-essentials`; physics `z-awesome-gamedev-godot-physics`; UI `z-awesome-gamedev-godot-ui-control`; animation
  `z-awesome-gamedev-godot-animation`; shaders `z-awesome-gamedev-godot-shaders`; data `z-awesome-gamedev-godot-resources`; audio `z-awesome-gamedev-godot-audio`;
  netcode `z-awesome-gamedev-godot-multiplayer`; ship `z-awesome-gamedev-godot-export`.
- **Unity**: scripting `z-awesome-gamedev-unity-csharp-scripting`; input `z-awesome-gamedev-unity-input-system`;
  physics `z-awesome-gamedev-unity-physics`; animation `z-awesome-gamedev-unity-animation`; data `z-awesome-gamedev-unity-scriptableobjects`; 2D
  `z-awesome-gamedev-unity-tilemap-2d`; AI nav `z-awesome-gamedev-unity-navmesh`; ship `z-awesome-gamedev-unity-build-pipeline`.
- **Unreal**: visual scripting `z-awesome-gamedev-unreal-blueprints`; C++ gameplay
  `z-awesome-gamedev-unreal-cpp-gameplay`; input `z-awesome-gamedev-unreal-enhanced-input`; AI `z-awesome-gamedev-unreal-behavior-trees`; VFX
  `z-awesome-gamedev-unreal-niagara`; ship `z-awesome-gamedev-unreal-packaging`.
- **Web**: `z-awesome-gamedev-phaser-core`, `z-awesome-gamedev-phaser-arcade-physics`; `z-awesome-gamedev-pixijs-rendering`;
  `z-awesome-gamedev-threejs-scene-setup`, `z-awesome-gamedev-threejs-gltf-loading`, `z-awesome-gamedev-threejs-materials-lighting`.
- **Other**: `z-awesome-gamedev-bevy-ecs`, `z-awesome-gamedev-pygame-core`, `z-awesome-gamedev-love2d-core`, `z-awesome-gamedev-roblox-luau`,
  `z-awesome-gamedev-roblox-datastores`.

### 3b. Disciplines — load **with** the engine skill (concept ↔ engine API)

| Concept (`says:`) | Discipline skill | Pairs with (engine API) |
|-------------------|------------------|-------------------------|
| enemy AI, behavior tree, pathfinding, steering | `z-awesome-gamedev-game-ai` | `z-awesome-gamedev-unity-navmesh` / `z-awesome-gamedev-unreal-behavior-trees` / Godot nav |
| procedural, noise, seed, dungeon generator | `z-awesome-gamedev-procedural-gen` | engine tilemap/grid skill |
| dialogue, Yarn, Ink, conversation tree | `z-awesome-gamedev-dialogue-systems` | engine UI skill |
| save/load, slots, persistence | `z-awesome-gamedev-save-systems` | `z-awesome-gamedev-roblox-datastores` / engine IO |
| adaptive music, mixer, ducking, SFX | `z-awesome-gamedev-audio-design` | `z-awesome-gamedev-godot-audio` / Unity AudioMixer |
| shader, fragment, dissolve/outline | `z-awesome-gamedev-shader-programming` | `z-awesome-gamedev-godot-shaders` / engine material |
| jitter, tunneling, fixed timestep | `z-awesome-gamedev-physics-tuning` | `z-awesome-gamedev-godot-physics` / `z-awesome-gamedev-unity-physics` |
| whitebox, blockout, tile layout, pacing | `z-awesome-gamedev-level-design` | `z-awesome-gamedev-godot-tilemap` / `z-awesome-gamedev-unity-tilemap-2d` |
| rebind, gamepad, input buffering | `z-awesome-gamedev-input-systems` | `z-awesome-gamedev-unity-input-system` / `z-awesome-gamedev-unreal-enhanced-input` / Godot InputMap |
| screen shake, hit-stop, juice, squash & stretch, "make it punchy" | `z-awesome-gamedev-game-feel` | engine animation/tween + `z-awesome-gamedev-camera-systems` (shake) |
| camera follow, deadzone, look-ahead, orbit, first-person | `z-awesome-gamedev-camera-systems` | `z-awesome-gamedev-godot-2d-movement` / `z-awesome-gamedev-godot-3d-essentials` / Cinemachine |
| HUD, menu, UI layout, scaling, safe area, focus nav | `z-awesome-gamedev-game-ui-ux` | `z-awesome-gamedev-godot-ui-control` / Unity UI (UGUI/UI Toolkit) |
| low FPS, optimize, draw calls, GC spike, pooling, profiler | `z-awesome-gamedev-performance-optimization` | engine profiler + `z-awesome-gamedev-physics-tuning` |

### 3c. Genres — **compose** engine + disciplines (bind `*` to the detected engine)

| Genre (`says:`) | composes |
|-----------------|----------|
| platformer, jump, double jump | `z-awesome-gamedev-godot-2d-movement` (or engine physics) + `z-awesome-gamedev-godot-tilemap`/`z-awesome-gamedev-unity-tilemap-2d` + `z-awesome-gamedev-level-design` + `z-awesome-gamedev-camera-systems` + `z-awesome-gamedev-game-feel` |
| roguelike, procedural dungeon, permadeath | `z-awesome-gamedev-procedural-gen` + `z-awesome-gamedev-godot-tilemap`/`z-awesome-gamedev-unity-tilemap-2d` + `z-awesome-gamedev-game-ai` + `z-awesome-gamedev-save-systems` + `z-awesome-gamedev-game-feel` |
| RPG, stats, inventory, quests | `z-awesome-gamedev-godot-resources`/`z-awesome-gamedev-unity-scriptableobjects` + `z-awesome-gamedev-dialogue-systems` + `z-awesome-gamedev-save-systems` + `z-awesome-gamedev-game-ui-ux` |
| FPS, first-person, hitscan | `z-awesome-gamedev-godot-3d-essentials`/`z-awesome-gamedev-unreal-cpp-gameplay` + `z-awesome-gamedev-input-systems` + `z-awesome-gamedev-game-ai` + `z-awesome-gamedev-camera-systems` + `z-awesome-gamedev-game-feel` |
| tower defense, waves, lanes | `z-awesome-gamedev-game-ai` + engine movement + `z-awesome-gamedev-level-design` + `z-awesome-gamedev-game-ui-ux` |
| card game, deckbuilder, TCG | `z-awesome-gamedev-godot-resources`/`z-awesome-gamedev-unity-scriptableobjects` + `z-awesome-gamedev-game-ui-ux` (+ engine UI) |
| visual novel, branching story | `z-awesome-gamedev-dialogue-systems` + `z-awesome-gamedev-save-systems` + `z-awesome-gamedev-game-ui-ux` |
| survival, crafting, gathering | `z-awesome-gamedev-save-systems` + `z-awesome-gamedev-godot-resources`/`z-awesome-gamedev-unity-scriptableobjects` + `z-awesome-gamedev-procedural-gen` + `z-awesome-gamedev-game-ui-ux` |
| puzzle, match-3, grid logic | `z-awesome-gamedev-godot-tilemap`/`z-awesome-gamedev-unity-tilemap-2d` + `z-awesome-gamedev-level-design` + `z-awesome-gamedev-game-feel` |

### 3d. Workflows — engine-independent process & shipping

`z-awesome-gamedev-game-jam` (jam, 48-hour, Ludum Dare/GMTK) · `z-awesome-gamedev-prototype-fast` (vertical slice, MVP, greybox) ·
`z-awesome-gamedev-steam-publish` (Steam, Steamworks, depot; `steam_appid.txt`) · `z-awesome-gamedev-itch-publish` (itch.io, butler;
`.itch.toml`).

For the exhaustive per-skill trigger list and every engine binding, read
`references/routing-table.md`.

## 4. Read protocol (progressive disclosure)

1. **Index:** on ZCode the 66 descriptions are not preloaded. Decide from the
   tables in this file plus the fingerprint. Do **not** pre-read bodies, and
   do not scan the `skills/` tree to discover names.
2. **On selection:** read the body of **each chosen** skill's `SKILL.md` — **at most 3 to start**
   (the engine skill + the 1-2 most relevant), and only those. Never bulk-load a whole category.
3. **On demand:** read a skill's bundled `references/` files only when the subtask needs that
   depth (the skill body says when).
4. **Re-route on pivot:** if the task changes (movement → saving) or a remaining routed skill
   becomes relevant, select and read it then instead of keeping everything loaded.

Announce what you load and why, e.g.: *"Detected Godot (`project.godot`). Loading
`z-awesome-gamedev-godot-2d-movement` for the controller and `z-awesome-gamedev-platformer` for jump feel; will open the platformer
skill's `feel-tuning.md` reference if you want coyote-time/buffering."*

## 5. Composition rules

- **One engine set, additive concepts.** Exactly one engine skill set; add the disciplines the
  task needs and usually **at most one** genre. Workflows attach independently. **Cap the initial
  load at 3 skills** — the engine skill + the 1-2 most relevant; a genre's full `composes` list
  (§3c) stays the exhaustive reference, and the remainder is loaded on demand (§4.4).
- **Order:** engine fundamentals → discipline concept → genre orchestration → workflow.
- **Ownership on overlap:** the **engine** skill owns API/syntax; the **discipline** skill owns
  the portable concept/algorithm and defers to the engine skill for code; the **genre** skill owns
  structure/glue and links out instead of re-teaching a primitive.
- **Hand-offs:** when a genre's `composes` names a slot like `*-2d-movement`, bind it to the
  detected engine. If that engine lacks the exact skill, see §6 and `references/routing-table.md`
  ("Binding gaps").

## 6. Unknown-engine & no-skill fallback

**Engine unknown** (no fingerprint, no engine named):

1. Check the request for a plain-text engine name ("in Unity", "using Phaser"). If found, adopt it.
2. If the task is a pure concept/genre/workflow question, route straight to the engine-agnostic
   discipline/genre/workflow skill — no engine needed ("what's a good save format?" → `z-awesome-gamedev-save-systems`).
3. Only if engine choice actually blocks the answer, ask **one** targeted question ("Which engine —
   Godot, Unity, Unreal, or a web/other engine?"). If the user has no preference and one is needed,
   **default to Godot** (the most fully covered engine here) and say so.
4. Never invent an engine or load an engine skill on a guess.

**Engine known but no skill covers the subtask:** load the closest engine skill plus the relevant
discipline and **state the gap** plainly (e.g. "no dedicated Unity 2D-movement skill; using
`z-awesome-gamedev-unity-csharp-scripting` + `z-awesome-gamedev-unity-physics`"). Never fabricate a skill name.

**Conflicting/multiple genres:** pick the dominant genre from the phrasing; mention the secondary
and offer to load it if the user confirms.

## Worked examples

| Request | Detected engine | Skills loaded (in order) |
|---------|-----------------|--------------------------|
| "add a double jump to my Godot player" | Godot (`project.godot`) | `z-awesome-gamedev-godot-2d-movement` → `z-awesome-gamedev-platformer` |
| "make an inventory for my Unity RPG" | Unity (`Assets/`+`ProjectSettings/`) | `z-awesome-gamedev-unity-scriptableobjects` → `z-awesome-gamedev-rpg` → `z-awesome-gamedev-save-systems` |
| "procedural dungeon roguelike in Godot" | Godot | `z-awesome-gamedev-godot-tilemap` → `z-awesome-gamedev-procedural-gen` → `z-awesome-gamedev-roguelike` |
| "branching dialogue from a `.yarn` file" | (none required) | `z-awesome-gamedev-dialogue-systems` (+ engine UI skill if an engine is detected) |
| "how do I design save slots with migration?" | (none) | `z-awesome-gamedev-save-systems` only |
| "publish my game on itch with butler" | (any/none) | `z-awesome-gamedev-itch-publish` only |
| "I want to make a game but don't know what to use" | unknown → ask, default Godot | router asks once; then e.g. `z-awesome-gamedev-godot-nodes-scenes` |
| "make hits feel punchy in my Godot game" | Godot (`project.godot`) | `z-awesome-gamedev-game-feel` (+ `z-awesome-gamedev-camera-systems` for shake) |
| "the camera should follow my player smoothly" | (detected engine) | `z-awesome-gamedev-camera-systems` (+ engine movement skill) |
| "my Unity game drops to 30 FPS, optimize it" | Unity (`Assets/`+`ProjectSettings/`) | `z-awesome-gamedev-performance-optimization` (profile first) → engine skill |

## References

- Full engine fingerprints, secondary signals, and disambiguation: `references/engine-detection.md`.
- Exhaustive per-skill trigger words, engine bindings, and binding gaps: `references/routing-table.md`.

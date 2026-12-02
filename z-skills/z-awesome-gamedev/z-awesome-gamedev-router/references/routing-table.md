# Full routing table — every authored skill

The exhaustive `task → category → skill` lookup the router body summarizes. Every name here is a
bare skill name, unique repo-wide (no folder paths). Trigger words (`says:`) and file signals
(`files:`) are the cues that should select each skill. `*` in a binding is filled with the
**detected** engine (router body §1); where an engine lacks the exact skill, see "Binding gaps".

## Engine skills

### Godot (target Godot 4.x) — read after `project.godot` is detected

| Skill | Pick it when the request says / file signal |
|-------|---------------------------------------------|
| `z-awesome-gamedev-godot-gdscript` | "GDScript", `_ready`/`_process`, typing, `@export`, `await`; `*.gd` |
| `z-awesome-gamedev-godot-nodes-scenes` | "scene", "node tree", "instance a scene", autoloads, `PackedScene`; `*.tscn` |
| `z-awesome-gamedev-godot-signals-groups` | "signal", "emit", "connect", "groups", decoupling/observer |
| `z-awesome-gamedev-godot-2d-movement` | "2D movement", "platformer controller", `CharacterBody2D`, `move_and_slide` |
| `z-awesome-gamedev-godot-tilemap` | "tilemap", "tileset", "autotile", `TileMapLayer`; tileset `*.tres` |
| `z-awesome-gamedev-godot-physics` | "rigidbody", "area2d", "collision layer", "raycast" (2D + 3D) |
| `z-awesome-gamedev-godot-ui-control` | "UI", "Control node", "anchors", "theme", "HUD" |
| `z-awesome-gamedev-godot-animation` | `AnimationPlayer`, `AnimationTree`, "blend", `Tween` |
| `z-awesome-gamedev-godot-shaders` | "Godot shader", "gdshader", fragment/vertex, screen-reading; `*.gdshader` |
| `z-awesome-gamedev-godot-3d-essentials` | "3D", `Camera3D`, `WorldEnvironment`, `GridMap`; `Node3D` |
| `z-awesome-gamedev-godot-resources` | "custom Resource", "data resource", `.tres`, `ResourceLoader` |
| `z-awesome-gamedev-godot-audio` | "Godot audio", "audio bus", "play sound/music", sync-to-beat |
| `z-awesome-gamedev-godot-multiplayer` | "multiplayer", "RPC", "networked", `MultiplayerSpawner`; `@rpc` |
| `z-awesome-gamedev-godot-export` | "export Godot", "build for web/windows", `export_presets.cfg` |
| `z-awesome-gamedev-godot-csharp` | "Godot C#", "GodotSharp", "C# signals in Godot"; `*.cs` + `*.csproj` in a Godot project |

### Unity (target Unity 6 / 6000.0 LTS)

| Skill | Pick it when |
|-------|--------------|
| `z-awesome-gamedev-unity-csharp-scripting` | "Unity script", `MonoBehaviour`, `Start`/`Update`, coroutines; `*.cs` + `*.asmdef` |
| `z-awesome-gamedev-unity-input-system` | "Input System", `InputAction`, "action map"; `*.inputactions` |
| `z-awesome-gamedev-unity-physics` | "Unity physics", `Rigidbody`, "collision layers", "joint" |
| `z-awesome-gamedev-unity-animation` | "Animator", "state machine", "blend tree", "Mecanim"; `*.controller` |
| `z-awesome-gamedev-unity-scriptableobjects` | `ScriptableObject`, "SO architecture", "data asset", event channels |
| `z-awesome-gamedev-unity-tilemap-2d` | "Unity tilemap", "tile palette", "rule tile" |
| `z-awesome-gamedev-unity-navmesh` | `NavMesh`, `NavMeshAgent`, "pathfinding in Unity" |
| `z-awesome-gamedev-unity-build-pipeline` | "build Unity", "player settings", "IL2CPP", "Addressables" |

### Unreal (target UE 5.4+)

| Skill | Pick it when |
|-------|--------------|
| `z-awesome-gamedev-unreal-blueprints` | "Blueprint", "BP graph", "event graph"; Blueprint `*.uasset` |
| `z-awesome-gamedev-unreal-cpp-gameplay` | "Unreal C++", `GameMode`, `Pawn`, `ACharacter`; `Source/**/*.cpp` + `*.Build.cs` |
| `z-awesome-gamedev-unreal-enhanced-input` | "Enhanced Input", "Input Mapping Context", `IA_`/`IMC_` |
| `z-awesome-gamedev-unreal-behavior-trees` | "Behavior Tree", "Blackboard", `AIController`, `BTTask`; `BT_`/`BB_` |
| `z-awesome-gamedev-unreal-niagara` | "Niagara", "VFX", "particle system"; `NS_`/`NE_` |
| `z-awesome-gamedev-unreal-packaging` | "package Unreal", "cook content", "shipping build" |

### Web engines — detected from `package.json` + imports

| Skill | Pick it when |
|-------|--------------|
| `z-awesome-gamedev-phaser-core` | "Phaser", "Phaser scene", `preload`/`create`/`update`; dep `phaser` |
| `z-awesome-gamedev-phaser-arcade-physics` | "Arcade Physics", "collider", "overlap", world bounds |
| `z-awesome-gamedev-pixijs-rendering` | "PixiJS", "Pixi sprite", "stage", `Container`; dep `pixi.js` |
| `z-awesome-gamedev-threejs-scene-setup` | "three.js", `THREE.Scene`, `WebGLRenderer`, render loop; dep `three` |
| `z-awesome-gamedev-threejs-gltf-loading` | "load gltf", `GLTFLoader`, `AnimationMixer`; `*.gltf`/`*.glb` |
| `z-awesome-gamedev-threejs-materials-lighting` | `MeshStandardMaterial`, "lighting", "shadows", env maps |

### Other engines

| Skill | Pick it when |
|-------|--------------|
| `z-awesome-gamedev-bevy-ecs` | "Bevy", "ECS system/query", `Commands`, "Bevy plugin"; `Cargo.toml` dep `bevy` |
| `z-awesome-gamedev-pygame-core` | "pygame", "blit", "sprite group", game loop; `import pygame` |
| `z-awesome-gamedev-love2d-core` | "LÖVE", "love2d", `love.draw`, `love.update(dt)`; `main.lua`/`conf.lua`/`*.love` |
| `z-awesome-gamedev-roblox-luau` | "Roblox", "Luau", `RemoteEvent`, services; `*.luau` + `*.rbxl(x)` / Rojo |
| `z-awesome-gamedev-roblox-datastores` | "DataStore", "save player data", `GetDataStore`; `DataStoreService` |

## Disciplines — cross-engine concepts, load **with** the engine skill

| Concept skill | `says:` triggers | Pairs with (engine API skill) |
|---------------|------------------|-------------------------------|
| `z-awesome-gamedev-game-ai` | enemy AI, behavior tree, state machine, steering, pathfinding | `z-awesome-gamedev-unity-navmesh` / `z-awesome-gamedev-unreal-behavior-trees` / Godot nav (`z-awesome-gamedev-godot-nodes-scenes` + `z-awesome-gamedev-godot-physics`) |
| `z-awesome-gamedev-procedural-gen` | procedural generation, perlin/simplex noise, random seed, dungeon generator | engine tilemap/grid: `z-awesome-gamedev-godot-tilemap` / `z-awesome-gamedev-unity-tilemap-2d` / `z-awesome-gamedev-godot-3d-essentials` |
| `z-awesome-gamedev-dialogue-systems` | dialogue system, branching dialogue, Yarn Spinner, Ink, conversation tree; `*.yarn`/`*.ink` | engine UI: `z-awesome-gamedev-godot-ui-control` / Unity UI |
| `z-awesome-gamedev-save-systems` | save system, save/load, persistence, save slots; `save*.json`/`*.sav` | `z-awesome-gamedev-roblox-datastores` / Godot IO / engine serialization |
| `z-awesome-gamedev-audio-design` | audio design, adaptive music, audio mixer, ducking, SFX | `z-awesome-gamedev-godot-audio` / Unity AudioMixer |
| `z-awesome-gamedev-shader-programming` | shader, fragment shader, dissolve/outline effect, GLSL/HLSL; `*.gdshader`/`*.shader`/`*.hlsl` | `z-awesome-gamedev-godot-shaders` / engine material docs |
| `z-awesome-gamedev-physics-tuning` | physics feel, jitter/tunneling, fixed timestep, collision tuning | `z-awesome-gamedev-godot-physics` / `z-awesome-gamedev-unity-physics` |
| `z-awesome-gamedev-level-design` | level design, whitebox/blockout, tilemap layout, pacing | `z-awesome-gamedev-godot-tilemap` / `z-awesome-gamedev-unity-tilemap-2d` / `z-awesome-gamedev-godot-3d-essentials` (GridMap) |
| `z-awesome-gamedev-input-systems` | input mapping, rebind controls, gamepad support, input buffering; `*.inputactions`/IMC | `z-awesome-gamedev-unity-input-system` / `z-awesome-gamedev-unreal-enhanced-input` / Godot InputMap |
| `z-awesome-gamedev-game-feel` | game feel, juice, screen shake, hit-stop/freeze frame, squash & stretch, knockback, "make it punchy/satisfying" | engine animation/tween (`z-awesome-gamedev-godot-animation`/`z-awesome-gamedev-unity-animation`) + `z-awesome-gamedev-camera-systems` (shake) + `z-awesome-gamedev-audio-design` |
| `z-awesome-gamedev-camera-systems` | camera follow, follow camera, deadzone, look-ahead, camera bounds/limits, third-person/orbit camera, first-person look, Cinemachine, camera jitter | `z-awesome-gamedev-godot-2d-movement`/`z-awesome-gamedev-godot-3d-essentials` / Unity Cinemachine 3 / Godot `Camera2D`/`Camera3D` |
| `z-awesome-gamedev-game-ui-ux` | HUD, health bar, main/pause/settings menu, UI layout, anchors, UI scaling, aspect ratio, safe area, controller/keyboard menu nav | `z-awesome-gamedev-godot-ui-control` / Unity UI (UGUI/UI Toolkit) |
| `z-awesome-gamedev-performance-optimization` | performance, optimize, low/dropping FPS, frame drops, stutter, lag, frame budget, draw calls, batching, GC spikes, object pooling, profiler | engine profiler (Godot Monitors / Unity Profiler / Unreal `stat unit`) + `z-awesome-gamedev-physics-tuning` |

## Genres — whole-game templates, **compose** engine + disciplines

| Genre skill | `says:` triggers | composes (bind `*` to the detected engine) |
|-------------|------------------|---------------------------------------------|
| `z-awesome-gamedev-platformer` | platformer, jump mechanic, double jump, Mario-like | `z-awesome-gamedev-godot-2d-movement` (or engine physics) + `z-awesome-gamedev-godot-tilemap`/`z-awesome-gamedev-unity-tilemap-2d` + `z-awesome-gamedev-level-design` + `z-awesome-gamedev-camera-systems` + `z-awesome-gamedev-game-feel` |
| `z-awesome-gamedev-roguelike` | roguelike, procedural dungeon, permadeath, turn-based grid | `z-awesome-gamedev-procedural-gen` + `z-awesome-gamedev-godot-tilemap`/`z-awesome-gamedev-unity-tilemap-2d` + `z-awesome-gamedev-game-ai` + `z-awesome-gamedev-save-systems` + `z-awesome-gamedev-game-feel` |
| `z-awesome-gamedev-rpg` | RPG, stats/leveling, inventory, quest system | `z-awesome-gamedev-godot-resources`/`z-awesome-gamedev-unity-scriptableobjects` + `z-awesome-gamedev-dialogue-systems` + `z-awesome-gamedev-save-systems` + `z-awesome-gamedev-game-ui-ux` |
| `z-awesome-gamedev-fps-shooter` | FPS, first-person shooter, hitscan, aim/shoot | `z-awesome-gamedev-godot-3d-essentials`/`z-awesome-gamedev-unreal-cpp-gameplay` + `z-awesome-gamedev-input-systems` + `z-awesome-gamedev-game-ai` + `z-awesome-gamedev-camera-systems` + `z-awesome-gamedev-game-feel` |
| `z-awesome-gamedev-tower-defense` | tower defense, wave spawner, enemy path, tower targeting | `z-awesome-gamedev-game-ai` + `z-awesome-gamedev-godot-2d-movement`/engine movement + `z-awesome-gamedev-level-design` + `z-awesome-gamedev-game-ui-ux` |
| `z-awesome-gamedev-card-game` | card game, deckbuilder, hand/deck/discard, TCG | `z-awesome-gamedev-godot-resources`/`z-awesome-gamedev-unity-scriptableobjects` + `z-awesome-gamedev-game-ui-ux` + `z-awesome-gamedev-godot-ui-control` (engine UI) |
| `z-awesome-gamedev-visual-novel` | visual novel, VN, branching story, choice menu; `*.ink`/`*.yarn` | `z-awesome-gamedev-dialogue-systems` + `z-awesome-gamedev-save-systems` + `z-awesome-gamedev-game-ui-ux` |
| `z-awesome-gamedev-survival-crafting` | survival game, crafting system, inventory, resource gathering | `z-awesome-gamedev-save-systems` + `z-awesome-gamedev-godot-resources`/`z-awesome-gamedev-unity-scriptableobjects` + `z-awesome-gamedev-procedural-gen` + `z-awesome-gamedev-game-ui-ux` |
| `z-awesome-gamedev-puzzle` | puzzle game, match-3, grid logic, tile-matching | `z-awesome-gamedev-godot-tilemap`/`z-awesome-gamedev-unity-tilemap-2d` + `z-awesome-gamedev-level-design` + `z-awesome-gamedev-game-feel` |

## Workflows — process & shipping, engine-independent

| Workflow skill | `says:` / `files:` triggers |
|----------------|------------------------------|
| `z-awesome-gamedev-game-jam` | game jam, 48-hour game, Ludum Dare / GMTK, jam submission |
| `z-awesome-gamedev-prototype-fast` | prototype fast, vertical slice, MVP game, greybox |
| `z-awesome-gamedev-steam-publish` | publish on Steam, Steamworks, store page, depot/build upload; `steam_appid.txt` |
| `z-awesome-gamedev-itch-publish` | publish on itch, itch.io page, `butler push`, upload build; `.itch.toml` |

## Binding gaps (be honest; do not fabricate a skill)

The collection does not yet have a skill for every engine × concept. Several cross-cutting
concerns are now covered **engine-neutrally** by disciplines that pair with any detected engine —
camera work (`z-awesome-gamedev-camera-systems`), HUD/menus (`z-awesome-gamedev-game-ui-ux`), juice/feedback (`z-awesome-gamedev-game-feel`), and
performance (`z-awesome-gamedev-performance-optimization`) — so those are no longer gaps; bind them on top of the
engine. The remaining true gaps are engine-specific primitives. When a genre binding names a slot
the detected engine lacks, load the closest skill(s) and **state the gap** plainly:

- **No `*-2d-movement` for Unity / Unreal / web.** For a Unity platformer, bind movement to
  `z-awesome-gamedev-unity-csharp-scripting` + `z-awesome-gamedev-unity-physics`; for Phaser, `z-awesome-gamedev-phaser-arcade-physics`. Say there is
  no dedicated `unity-2d-movement` skill.
- **No dedicated 3D-essentials for Unity.** For a Unity FPS, use `z-awesome-gamedev-unity-csharp-scripting` +
  `z-awesome-gamedev-unity-physics` + `z-awesome-gamedev-unity-navmesh`; only Godot has `z-awesome-gamedev-godot-3d-essentials` and Unreal has
  `z-awesome-gamedev-unreal-cpp-gameplay`.
- **No `*-tilemap` for web / Bevy / pygame / Roblox / LÖVE.** Use `z-awesome-gamedev-level-design` for the concept
  and the engine's rendering skill for drawing; note the missing engine tilemap skill.
- **No engine-specific save skill except Roblox.** `z-awesome-gamedev-save-systems` owns the concept and cites
  Godot IO; `z-awesome-gamedev-roblox-datastores` is the one engine-specific persistence skill.
